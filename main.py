from __future__ import annotations

import importlib
import json
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
TOKEN = os.getenv("DISCORD_TOKEN", "").strip()
GUILD_ID_RAW = os.getenv("GUILD_ID", "").strip()
if not TOKEN:
    raise SystemExit("Falta DISCORD_TOKEN en .env. Copia .env.example como .env y añade el token.")
if not GUILD_ID_RAW.isdigit():
    raise SystemExit("GUILD_ID debe ser el ID numérico del servidor en .env.")
GUILD_ID = int(GUILD_ID_RAW)
GUILD_REF = discord.Object(id=GUILD_ID)

import config  # noqa: E402  (config.py es el único archivo que el usuario personaliza)

LOG_PATH = BASE_DIR / "bot.log"
STATE_PATH = BASE_DIR / "state.json"
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    handlers=[logging.StreamHandler(sys.stdout), logging.FileHandler(LOG_PATH, encoding="utf-8")],
)
log = logging.getLogger("silent_night")

DEFAULT_STATE: dict[str, Any] = {
    "roles": {},
    "categories": {},
    "channels": {},
    "guide_messages": {},
    "last_apply": None,
    "last_apply_summary": None,
}


def load_state() -> dict[str, Any]:
    if not STATE_PATH.exists():
        return json.loads(json.dumps(DEFAULT_STATE))
    try:
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        for key, value in DEFAULT_STATE.items():
            data.setdefault(key, value.copy() if isinstance(value, dict) else value)
        return data
    except (OSError, json.JSONDecodeError):
        log.exception("No se pudo leer state.json; se inicia un estado vacío.")
        return json.loads(json.dumps(DEFAULT_STATE))


def save_state(state: dict[str, Any]) -> None:
    temp = STATE_PATH.with_suffix(".json.tmp")
    temp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(STATE_PATH)


STATE = load_state()


def reload_config() -> None:
    global config
    config = importlib.reload(config)
    validate_config()


def flatten_channels(cfg: Any | None = None) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    cfg = cfg or config
    result: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for category in cfg.CATEGORIES:
        for channel in category.get("channels", []):
            result.append((category, channel))
    return result


def validate_config() -> None:
    role_keys = [r["key"] for r in config.ROLES]
    if len(role_keys) != len(set(role_keys)):
        raise ValueError("Hay claves de roles duplicadas en config.py")
    known_roles = set(role_keys)
    category_keys = [c["key"] for c in config.CATEGORIES]
    if len(category_keys) != len(set(category_keys)):
        raise ValueError("Hay claves de categorías duplicadas en config.py")
    channel_keys = [ch["key"] for _, ch in flatten_channels()]
    if len(channel_keys) != len(set(channel_keys)):
        raise ValueError("Hay claves de canales duplicadas en config.py")
    all_names: list[str] = []
    for category in config.CATEGORIES:
        if category.get("access") not in config.ROLE_GROUPS and category.get("access") != "public":
            raise ValueError(f"Acceso desconocido en categoría {category['key']}: {category.get('access')}")
        if category.get("write") not in config.ROLE_GROUPS and category.get("write") != "none":
            raise ValueError(f"Escritura desconocida en categoría {category['key']}: {category.get('write')}")
        for channel in category.get("channels", []):
            if channel.get("type", "text") not in {"text", "voice"}:
                raise ValueError(f"Tipo de canal inválido en {channel['key']}")
            if len(channel["name"]) > 100:
                raise ValueError(f"Nombre demasiado largo: {channel['key']}")
            all_names.append(channel["name"])
            access = channel.get("access") or category["access"]
            write = channel.get("write") if channel.get("write") is not None else category["write"]
            if access not in config.ROLE_GROUPS and access != "public":
                raise ValueError(f"Acceso desconocido en canal {channel['key']}: {access}")
            if write not in config.ROLE_GROUPS and write != "none":
                raise ValueError(f"Escritura desconocida en canal {channel['key']}: {write}")
    for group_name, members in config.ROLE_GROUPS.items():
        for role_key in members:
            if role_key != "@everyone" and role_key not in known_roles:
                raise ValueError(f"ROLE_GROUPS['{group_name}'] contiene un rol inexistente: {role_key}")
    for key in config.ROLE_ORDER:
        if key not in known_roles:
            raise ValueError(f"ROLE_ORDER contiene un rol inexistente: {key}")


validate_config()


def role_permissions(spec: dict[str, Any]) -> discord.Permissions:
    permissions = discord.Permissions.none()
    for permission_name in spec.get("permissions", []):
        if not hasattr(permissions, permission_name):
            raise ValueError(f"Permiso Discord desconocido en rol {spec['key']}: {permission_name}")
        setattr(permissions, permission_name, True)
    return permissions


def build_overwrites(
    guild: discord.Guild,
    access_key: str,
    write_key: str,
    roles_by_key: dict[str, discord.Role],
    bot_member: discord.Member | None,
) -> dict[Any, discord.PermissionOverwrite]:
    access_roles = set(config.ROLE_GROUPS.get(access_key, []))
    write_roles = set(config.ROLE_GROUPS.get(write_key, [])) if write_key != "none" else set()
    if access_key == "public":
        access_roles.add("@everyone")
    if write_key == "everyone" or "@everyone" in write_roles:
        access_roles.add("@everyone")

    overwrites: dict[Any, discord.PermissionOverwrite] = {}
    everyone_view = access_key == "public" or "@everyone" in access_roles
    everyone_send = write_key == "everyone" or "@everyone" in write_roles
    overwrites[guild.default_role] = discord.PermissionOverwrite(
        view_channel=everyone_view,
        read_message_history=everyone_view,
        send_messages=everyone_send,
        embed_links=everyone_send,
        attach_files=everyone_send,
        add_reactions=everyone_send,
        connect=everyone_view,
        speak=everyone_send,
    )

    for role_key, role in roles_by_key.items():
        can_view = role_key in access_roles or access_key == "public" or write_key == "everyone"
        can_send = can_view and (write_key == "everyone" or role_key in write_roles)
        overwrites[role] = discord.PermissionOverwrite(
            view_channel=can_view,
            read_message_history=can_view,
            send_messages=can_send,
            embed_links=can_send,
            attach_files=can_send,
            add_reactions=can_send,
            connect=can_view,
            speak=can_send,
        )

    # El bot conserva acceso incluso en categorías privadas.
    if bot_member:
        bot_overwrite = discord.PermissionOverwrite(
            view_channel=True, read_message_history=True, send_messages=True,
            embed_links=True, attach_files=True, manage_messages=True,
            connect=True, speak=True,
        )
        for bot_role in bot_member.roles:
            if bot_role != guild.default_role:
                overwrites[bot_role] = bot_overwrite

    return overwrites


async def ensure_roles(guild: discord.Guild) -> tuple[dict[str, discord.Role], list[str]]:
    role_map: dict[str, discord.Role] = {}
    notes: list[str] = []
    role_state = STATE.setdefault("roles", {})
    for spec in config.ROLES:
        key = spec["key"]
        saved = role_state.get(key, {})
        role = guild.get_role(int(saved.get("id", 0))) if saved.get("id") else None
        if role is None:
            role = discord.utils.get(guild.roles, name=spec["name"])
            if role is not None:
                notes.append(f"Rol existente adoptado: {spec['name']}")
        if role is None:
            role = await guild.create_role(
                name=spec["name"],
                permissions=role_permissions(spec),
                colour=discord.Colour.from_str(spec.get("color", "#777777")),
                hoist=bool(spec.get("hoist", False)),
                mentionable=bool(spec.get("mentionable", False)),
                reason="SILENT NIGHT | Aplicación de config.py",
            )
            notes.append(f"Rol creado: {spec['name']}")
        else:
            edit_kwargs: dict[str, Any] = {
                "name": spec["name"],
                "colour": discord.Colour.from_str(spec.get("color", "#777777")),
                "hoist": bool(spec.get("hoist", False)),
                "mentionable": bool(spec.get("mentionable", False)),
                "reason": "SILENT NIGHT | Actualización de config.py",
            }
            # Solo sobrescribe permisos cuando se han definido explícitamente.
            if "permissions" in spec:
                edit_kwargs["permissions"] = role_permissions(spec)
            await role.edit(**edit_kwargs)
        role_map[key] = role
        role_state[key] = {"id": role.id, "name": role.name, "managed": True}
        save_state(STATE)

    # Intenta respetar ROLE_ORDER sin colocar ningún rol por encima del bot.
    try:
        bot_member = guild.me
        if bot_member:
            top = bot_member.top_role.position - 1
            ordered = [role_map[key] for key in config.ROLE_ORDER if key in role_map]
            if top >= len(ordered) and ordered:
                positions = {role: top - index for index, role in enumerate(ordered)}
                await guild.edit_role_positions(positions=positions, reason="SILENT NIGHT | Orden jerárquico")
            else:
                notes.append("No se pudo ordenar automáticamente: coloca el rol del bot por encima de los roles SN.")
    except discord.Forbidden:
        notes.append("Discord bloqueó el orden de roles. Coloca el rol del bot por encima de los roles SN.")
    except discord.HTTPException as exc:
        notes.append(f"No se pudo actualizar el orden de roles: {exc}")

    founder_id = int(getattr(config, "FOUNDER_USER_ID", 0) or 0)
    founder_role = role_map.get("FOUNDER")
    if founder_id and founder_role:
        try:
            member = guild.get_member(founder_id) or await guild.fetch_member(founder_id)
            if founder_role not in member.roles:
                await member.add_roles(founder_role, reason="SILENT NIGHT | Asignación Founder desde config.py")
                notes.append(f"Rol FOUNDER asignado al usuario {founder_id}.")
        except discord.NotFound:
            notes.append("FOUNDER_USER_ID no pertenece a este servidor; no se asignó el rol FOUNDER.")
        except discord.Forbidden:
            notes.append("No se pudo asignar FOUNDER: sube el rol del bot por encima de FOUNDER.")
    return role_map, notes


async def ensure_category(
    guild: discord.Guild,
    spec: dict[str, Any],
    roles_by_key: dict[str, discord.Role],
    bot_member: discord.Member | None,
) -> discord.CategoryChannel:
    saved = STATE.setdefault("categories", {}).get(spec["key"], {})
    category = guild.get_channel(int(saved.get("id", 0))) if saved.get("id") else None
    if not isinstance(category, discord.CategoryChannel):
        category = discord.utils.get(guild.categories, name=spec["name"])
    overwrites = build_overwrites(guild, spec["access"], spec["write"], roles_by_key, bot_member)
    if category is None:
        category = await guild.create_category(
            name=spec["name"], overwrites=overwrites,
            reason="SILENT NIGHT | Aplicación de config.py",
        )
    else:
        await category.edit(
            name=spec["name"], overwrites=overwrites,
            reason="SILENT NIGHT | Actualización de config.py",
        )
    STATE["categories"][spec["key"]] = {"id": category.id, "name": category.name, "managed": True}
    save_state(STATE)
    return category


async def ensure_channel(
    guild: discord.Guild,
    category: discord.CategoryChannel,
    category_spec: dict[str, Any],
    spec: dict[str, Any],
    roles_by_key: dict[str, discord.Role],
    bot_member: discord.Member | None,
) -> tuple[discord.abc.GuildChannel, str]:
    key = spec["key"]
    saved = STATE.setdefault("channels", {}).get(key, {})
    channel = guild.get_channel(int(saved.get("id", 0))) if saved.get("id") else None
    expected_type = spec.get("type", "text")
    if expected_type == "text" and not isinstance(channel, discord.TextChannel):
        channel = None
    if expected_type == "voice" and not isinstance(channel, discord.VoiceChannel):
        channel = None

    if channel is None:
        same_category = [
            c for c in category.channels
            if c.name == spec["name"] and (
                (expected_type == "text" and isinstance(c, discord.TextChannel))
                or (expected_type == "voice" and isinstance(c, discord.VoiceChannel))
            )
        ]
        channel = same_category[0] if same_category else None

    access = spec.get("access") or category_spec["access"]
    write = spec.get("write") if spec.get("write") is not None else category_spec["write"]
    overwrites = build_overwrites(guild, access, write, roles_by_key, bot_member)
    reason = "SILENT NIGHT | Aplicación de config.py"

    if expected_type == "text":
        if channel is None:
            channel = await guild.create_text_channel(
                name=spec["name"], category=category, topic=spec.get("topic", ""),
                overwrites=overwrites, slowmode_delay=int(spec.get("slowmode", 0)), reason=reason,
            )
        else:
            await channel.edit(
                name=spec["name"], category=category, topic=spec.get("topic", ""),
                overwrites=overwrites, slowmode_delay=int(spec.get("slowmode", 0)), reason=reason,
            )
    else:
        if channel is None:
            channel = await guild.create_voice_channel(
                name=spec["name"], category=category, overwrites=overwrites,
                user_limit=int(spec.get("user_limit", 0)), reason=reason,
            )
        else:
            await channel.edit(
                name=spec["name"], category=category, overwrites=overwrites,
                user_limit=int(spec.get("user_limit", 0)), reason=reason,
            )

    STATE["channels"][key] = {"id": channel.id, "name": channel.name, "category": category.name, "type": expected_type, "managed": True}
    save_state(STATE)
    guide_status = "sin guía"
    if expected_type == "text" and config.PUBLISH_GUIDES and spec.get("guide"):
        guide_status = await ensure_guide(channel, spec)
    return channel, guide_status


async def ensure_guide(channel: discord.TextChannel, spec: dict[str, Any]) -> str:
    key = spec["key"]
    footer_marker = f"SILENT NIGHT | CONFIG:{key}"
    embed = discord.Embed(
        title=spec.get("guide_title", spec["name"].replace("-", " ").title()),
        description=spec.get("guide", "Guía del canal."),
        colour=discord.Colour.from_str(config.BRAND_COLOR),
    )
    embed.set_footer(text=footer_marker)
    message = None
    message_id = STATE.setdefault("guide_messages", {}).get(key)
    if message_id:
        try:
            message = await channel.fetch_message(int(message_id))
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            message = None
    if message is None:
        try:
            async for candidate in channel.history(limit=40, oldest_first=False):
                if candidate.author.id == (bot.user.id if bot.user else 0) and candidate.embeds:
                    footer = candidate.embeds[0].footer.text or ""
                    if footer == footer_marker:
                        message = candidate
                        break
        except discord.Forbidden:
            pass
    if message is not None and config.UPDATE_GUIDES_IN_PLACE:
        await message.edit(embed=embed)
        status = "guía actualizada"
    else:
        message = await channel.send(embed=embed)
        status = "guía publicada"
    STATE["guide_messages"][key] = message.id
    save_state(STATE)
    if config.PIN_GUIDES:
        try:
            if not message.pinned:
                await message.pin(reason="SILENT NIGHT | Guía oficial del canal")
        except discord.Forbidden:
            status += " (sin permiso para fijar)"
    return status


async def prune_removed(guild: discord.Guild) -> list[str]:
    notes: list[str] = []
    if not config.DELETE_REMOVED_MANAGED:
        return notes
    desired_categories = {item["key"] for item in config.CATEGORIES}
    desired_channels = {channel["key"] for _, channel in flatten_channels()}
    desired_roles = {item["key"] for item in config.ROLES}

    # Primero elimina canales gestionados que ya no están en config.py.
    for key, entry in list(STATE.get("channels", {}).items()):
        if key in desired_channels or not entry.get("managed"):
            continue
        channel = guild.get_channel(int(entry.get("id", 0)))
        if channel is not None:
            try:
                await channel.delete(reason="SILENT NIGHT | Eliminado de config.py con DELETE_REMOVED_MANAGED=True")
                notes.append(f"Canal retirado: {entry.get('name', key)}")
            except discord.HTTPException as exc:
                notes.append(f"No se pudo retirar canal {key}: {exc}")
        STATE["channels"].pop(key, None)
        STATE.get("guide_messages", {}).pop(key, None)
        save_state(STATE)

    for key, entry in list(STATE.get("categories", {}).items()):
        if key in desired_categories or not entry.get("managed"):
            continue
        category = guild.get_channel(int(entry.get("id", 0)))
        if isinstance(category, discord.CategoryChannel):
            if not category.channels:
                try:
                    await category.delete(reason="SILENT NIGHT | Eliminado de config.py")
                    notes.append(f"Categoría retirada: {entry.get('name', key)}")
                except discord.HTTPException as exc:
                    notes.append(f"No se pudo retirar categoría {key}: {exc}")
            else:
                notes.append(f"Categoría conservada porque contiene canales no gestionados: {entry.get('name', key)}")
        STATE["categories"].pop(key, None)
        save_state(STATE)

    for key, entry in list(STATE.get("roles", {}).items()):
        if key in desired_roles or not entry.get("managed"):
            continue
        role = guild.get_role(int(entry.get("id", 0)))
        if role is not None and role.name != "@everyone" and not role.managed:
            try:
                await role.delete(reason="SILENT NIGHT | Eliminado de config.py")
                notes.append(f"Rol retirado: {entry.get('name', key)}")
            except discord.HTTPException as exc:
                notes.append(f"No se pudo retirar rol {key}: {exc}")
        STATE["roles"].pop(key, None)
        save_state(STATE)
    return notes


async def apply_configuration(guild: discord.Guild) -> dict[str, Any]:
    validate_config()
    bot_member = guild.me
    roles_by_key, notes = await ensure_roles(guild)
    created_or_updated_categories = 0
    created_or_updated_channels = 0
    guide_results: dict[str, int] = {"published": 0, "updated": 0, "other": 0}

    for category_spec in config.CATEGORIES:
        category = await ensure_category(guild, category_spec, roles_by_key, bot_member)
        created_or_updated_categories += 1
        for channel_spec in category_spec.get("channels", []):
            channel, guide_status = await ensure_channel(
                guild, category, category_spec, channel_spec, roles_by_key, bot_member
            )
            created_or_updated_channels += 1
            if guide_status == "guía publicada":
                guide_results["published"] += 1
            elif guide_status == "guía actualizada":
                guide_results["updated"] += 1
            else:
                guide_results["other"] += 1

    prune_notes = await prune_removed(guild)
    notes.extend(prune_notes)
    STATE["last_apply"] = datetime.now(timezone.utc).isoformat()
    summary = {
        "roles": len(config.ROLES),
        "categories": created_or_updated_categories,
        "channels": created_or_updated_channels,
        "guides": guide_results,
        "notes": notes[:20],
    }
    STATE["last_apply_summary"] = summary
    save_state(STATE)
    return summary


def make_preview(guild: discord.Guild) -> str:
    missing_roles = [r for r in config.ROLES if discord.utils.get(guild.roles, name=r["name"]) is None]
    missing_categories = [c for c in config.CATEGORIES if discord.utils.get(guild.categories, name=c["name"]) is None]
    missing_channels = 0
    desired_text = 0
    desired_voice = 0
    for category in config.CATEGORIES:
        existing_cat = discord.utils.get(guild.categories, name=category["name"])
        for channel in category.get("channels", []):
            if channel.get("type", "text") == "text":
                desired_text += 1
                exists = existing_cat and any(isinstance(x, discord.TextChannel) and x.name == channel["name"] for x in existing_cat.channels)
            else:
                desired_voice += 1
                exists = existing_cat and any(isinstance(x, discord.VoiceChannel) and x.name == channel["name"] for x in existing_cat.channels)
            if not exists:
                missing_channels += 1
    return (
        f"**Configuración cargada desde `config.py`**\n"
        f"Roles definidos: **{len(config.ROLES)}** (faltan {len(missing_roles)})\n"
        f"Categorías definidas: **{len(config.CATEGORIES)}** (faltan {len(missing_categories)})\n"
        f"Canales de texto: **{desired_text}** · voz: **{desired_voice}**\n"
        f"Canales que faltan por nombre: **{missing_channels}**\n\n"
        f"**Limpieza de retirados:** {'ACTIVADA' if config.DELETE_REMOVED_MANAGED else 'desactivada'}\n"
        f"**Guías de canales:** {'activadas' if config.PUBLISH_GUIDES else 'desactivadas'}\n"
        "La vista previa no modifica el servidor."
    )


class SilentNightBot(commands.Bot):
    def __init__(self) -> None:
        intents = discord.Intents.none()
        intents.guilds = True
        super().__init__(command_prefix="!", intents=intents)
        self.auto_applied = False

    async def setup_hook(self) -> None:
        # Carga el módulo de tickets antes de sincronizar los comandos slash.
        await self.load_extension("tickets")
        synced = await self.tree.sync(guild=GUILD_REF)
        log.info("Comandos slash sincronizados en guild %s: %s", GUILD_ID, len(synced))

    async def on_ready(self) -> None:
        log.info("Conectado como %s (%s)", self.user, self.user.id if self.user else "n/a")
        ticket_cog = self.get_cog("TicketSystem")
        if ticket_cog is not None:
            await ticket_cog.restore_views()
        print("\n========================================")
        print("       SILENT NIGHT CONFIG BOT ONLINE")
        print("========================================")
        print("Edita config.py y ejecuta /sn_apply.")
        print("Comandos: /sn_preview /sn_apply /sn_status /sn_ticket_setup /sn_ticket_stats /sn_ticket_add")
        print("========================================\n")
        if config.AUTO_APPLY_ON_STARTUP and not self.auto_applied:
            self.auto_applied = True
            guild = self.get_guild(GUILD_ID)
            if guild:
                try:
                    summary = await apply_configuration(guild)
                    log.info("Auto-aplicación completada: %s", summary)
                except Exception:
                    log.exception("Error durante auto-aplicación")


bot = SilentNightBot()


def authorized(interaction: discord.Interaction) -> bool:
    if interaction.guild is None:
        return False
    founder_id = int(getattr(config, "FOUNDER_USER_ID", 0) or 0)
    return interaction.user.id == interaction.guild.owner_id or (
        founder_id != 0 and interaction.user.id == founder_id
    )


def can_manage(guild: discord.Guild) -> bool:
    me = guild.me
    if me is None:
        return False
    perms = me.guild_permissions
    return perms.manage_channels and perms.manage_roles


@bot.tree.command(name="sn_preview", description="Previsualiza lo que define config.py.", guild=GUILD_REF)
@app_commands.guild_only()
async def sn_preview(interaction: discord.Interaction) -> None:
    if not authorized(interaction):
        await interaction.response.send_message("Solo el propietario o Founder configurado puede usar este comando.", ephemeral=True)
        return
    try:
        reload_config()
        message = make_preview(interaction.guild)
        await interaction.response.send_message(message, ephemeral=True)
    except Exception as exc:
        log.exception("Error en sn_preview")
        await interaction.response.send_message(f"No se pudo leer config.py: `{exc}`", ephemeral=True)


@bot.tree.command(name="sn_apply", description="Aplica los cambios definidos en config.py.", guild=GUILD_REF)
@app_commands.guild_only()
async def sn_apply(interaction: discord.Interaction) -> None:
    if not authorized(interaction):
        await interaction.response.send_message("Solo el propietario o Founder configurado puede usar este comando.", ephemeral=True)
        return
    if not can_manage(interaction.guild):
        await interaction.response.send_message("Al bot le faltan Manage Channels o Manage Roles.", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        reload_config()
        summary = await apply_configuration(interaction.guild)
        notes = "\n".join(f"• {note}" for note in summary["notes"]) or "Sin avisos."
        await interaction.followup.send(
            "🌑 **SILENT NIGHT | CONFIGURACIÓN APLICADA**\n"
            f"Roles: **{summary['roles']}**\n"
            f"Categorías: **{summary['categories']}**\n"
            f"Canales: **{summary['channels']}**\n"
            f"Guías publicadas: **{summary['guides']['published']}**\n"
            f"Guías actualizadas: **{summary['guides']['updated']}**\n\n"
            f"**Avisos**\n{notes}\n\n"
            "El estado de gestión está guardado en `state.json`.",
            ephemeral=True,
        )
    except discord.Forbidden:
        await interaction.followup.send("Discord denegó una operación. Revisa Manage Channels, Manage Roles y la posición del rol del bot.", ephemeral=True)
    except Exception as exc:
        log.exception("Error aplicando config.py")
        await interaction.followup.send(f"Error aplicando la configuración: `{type(exc).__name__}: {exc}`. Revisa bot.log.", ephemeral=True)


@bot.tree.command(name="sn_status", description="Muestra el estado de la configuración aplicada.", guild=GUILD_REF)
@app_commands.guild_only()
async def sn_status(interaction: discord.Interaction) -> None:
    if not authorized(interaction):
        await interaction.response.send_message("Solo el propietario o Founder configurado puede usar este comando.", ephemeral=True)
        return
    roles = len(STATE.get("roles", {}))
    categories = len(STATE.get("categories", {}))
    channels = len(STATE.get("channels", {}))
    last_apply = STATE.get("last_apply") or "Todavía no aplicada"
    summary = STATE.get("last_apply_summary") or {}
    embed = discord.Embed(title="🌑 SILENT NIGHT | CONFIG STATUS", colour=discord.Colour.from_str(config.BRAND_COLOR))
    embed.add_field(name="Servidor", value=interaction.guild.name, inline=False)
    embed.add_field(name="Elementos registrados", value=f"Roles: {roles}\nCategorías: {categories}\nCanales: {channels}", inline=True)
    embed.add_field(name="Última aplicación", value=last_apply, inline=True)
    if summary:
        embed.add_field(name="Último resumen", value=f"Roles: {summary.get('roles', 0)} · Categorías: {summary.get('categories', 0)} · Canales: {summary.get('channels', 0)}", inline=False)
    embed.set_footer(text="Edita config.py y ejecuta /sn_apply para sincronizar cambios.")
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(name="sn_reload", description="Recarga config.py y muestra una vista previa.", guild=GUILD_REF)
@app_commands.guild_only()
async def sn_reload(interaction: discord.Interaction) -> None:
    if not authorized(interaction):
        await interaction.response.send_message("Solo el propietario o Founder configurado puede usar este comando.", ephemeral=True)
        return
    try:
        reload_config()
        await interaction.response.send_message("✅ `config.py` recargado.\n\n" + make_preview(interaction.guild) + "\n\nEjecuta `/sn_apply` para aplicar los cambios.", ephemeral=True)
    except Exception as exc:
        log.exception("Error recargando config.py")
        await interaction.response.send_message(f"Error en config.py: `{exc}`", ephemeral=True)


@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
    log.exception("Error de comando slash", exc_info=error)
    message = "Ha ocurrido un error. Revisa bot.log y no compartas tu token."
    try:
        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)
    except discord.HTTPException:
        log.exception("No se pudo mostrar el error")


if __name__ == "__main__":
    try:
        bot.run(TOKEN, log_handler=None)
    except discord.LoginFailure:
        raise SystemExit("Token no válido. Revisa DISCORD_TOKEN en .env; no lo compartas.")
    except KeyboardInterrupt:
        print("Bot detenido por el usuario.")
