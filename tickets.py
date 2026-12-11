from __future__ import annotations

import html
import io
import logging
import os
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands

import config

log = logging.getLogger("silent_night.tickets")
BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "tickets.sqlite3"
TRANSCRIPTS_DIR = BASE_DIR / "transcripts"
GUILD_ID_RAW = os.getenv("GUILD_ID", "0").strip()
GUILD_REF = discord.Object(id=int(GUILD_ID_RAW)) if GUILD_ID_RAW.isdigit() and int(GUILD_ID_RAW) > 0 else None


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def safe_slug(value: str) -> str:
    value = value.lower().strip()
    value = re.sub(r"[^a-z0-9-]+", "-", value)
    value = re.sub(r"-+", "-", value).strip("-")
    return (value or "usuario")[:18]


def ticket_cfg() -> dict[str, Any]:
    return getattr(config, "TICKET_SETTINGS", {})


def role_name_for_key(key: str) -> str | None:
    for spec in config.ROLES:
        if spec.get("key") == key:
            return str(spec.get("name"))
    return None


class TicketStore:
    """Persistencia local de tickets; independiente de state.json."""

    def __init__(self) -> None:
        self.conn = sqlite3.connect(DB_PATH)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                channel_id INTEGER,
                opener_id INTEGER NOT NULL,
                category_key TEXT NOT NULL,
                category_label TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'creating',
                claimed_by INTEGER,
                escalated INTEGER NOT NULL DEFAULT 0,
                control_message_id INTEGER,
                created_at TEXT NOT NULL,
                closed_at TEXT,
                closed_by INTEGER,
                transcript_path TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_tickets_guild_status
                ON tickets(guild_id, status);
            CREATE INDEX IF NOT EXISTS idx_tickets_opener_status
                ON tickets(opener_id, status);
            CREATE TABLE IF NOT EXISTS ticket_members (
                ticket_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                added_by INTEGER NOT NULL,
                added_at TEXT NOT NULL,
                PRIMARY KEY(ticket_id, user_id)
            );
            CREATE TABLE IF NOT EXISTS ticket_settings (
                guild_id INTEGER NOT NULL,
                setting_key TEXT NOT NULL,
                setting_value TEXT NOT NULL,
                PRIMARY KEY(guild_id, setting_key)
            );
            """
        )
        self.conn.commit()

    def execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        cur = self.conn.execute(sql, params)
        self.conn.commit()
        return cur

    def get_ticket(self, ticket_id: int) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM tickets WHERE id=?", (ticket_id,)
        ).fetchone()

    def get_by_channel(self, channel_id: int) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM tickets WHERE channel_id=?", (channel_id,)
        ).fetchone()

    def open_count(self, guild_id: int, user_id: int) -> int:
        row = self.conn.execute(
            "SELECT COUNT(*) AS n FROM tickets "
            "WHERE guild_id=? AND opener_id=? AND status IN ('creating','open')",
            (guild_id, user_id),
        ).fetchone()
        return int(row["n"])

    def active_tickets(self, guild_id: int) -> list[sqlite3.Row]:
        return list(self.conn.execute(
            "SELECT * FROM tickets WHERE guild_id=? AND status='open' "
            "AND control_message_id IS NOT NULL",
            (guild_id,),
        ).fetchall())

    def set_setting(self, guild_id: int, key: str, value: str) -> None:
        self.execute(
            "INSERT INTO ticket_settings(guild_id,setting_key,setting_value) VALUES(?,?,?) "
            "ON CONFLICT(guild_id,setting_key) DO UPDATE SET setting_value=excluded.setting_value",
            (guild_id, key, value),
        )

    def get_setting(self, guild_id: int, key: str) -> str | None:
        row = self.conn.execute(
            "SELECT setting_value FROM ticket_settings WHERE guild_id=? AND setting_key=?",
            (guild_id, key),
        ).fetchone()
        return str(row["setting_value"]) if row else None


class TicketCategorySelect(discord.ui.Select):
    def __init__(self, manager: "TicketSystem") -> None:
        self.manager = manager
        categories = ticket_cfg().get("categories", [])[:25]
        options = [
            discord.SelectOption(
                label=str(item["label"])[:100],
                value=str(item["key"]),
                description=str(item.get("description", "Abrir una solicitud."))[:100],
                emoji=item.get("emoji") or None,
            )
            for item in categories
        ]
        super().__init__(
            placeholder="Selecciona un departamento...",
            min_values=1,
            max_values=1,
            options=options,
            custom_id="sn_ticket:select_category",
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        item = self.manager.get_category_spec(self.values[0])
        if item is None:
            await interaction.response.send_message(
                "Esa categoría ya no está disponible. Contacta con dirección.",
                ephemeral=True,
            )
            return
        await interaction.response.send_modal(TicketCreateModal(self.manager, item))


class TicketPanelView(discord.ui.View):
    def __init__(self, manager: "TicketSystem") -> None:
        super().__init__(timeout=None)
        self.add_item(TicketCategorySelect(manager))


class TicketCreateModal(discord.ui.Modal):
    def __init__(self, manager: "TicketSystem", category_spec: dict[str, Any]) -> None:
        self.manager = manager
        self.category_spec = category_spec
        super().__init__(title=f"Solicitud | {category_spec['label']}"[:45], timeout=300)
        self.character = discord.ui.TextInput(
            label=str(category_spec.get("character_label", "Nombre de personaje"))[:45],
            placeholder="Escribe el nombre de tu personaje",
            required=True,
            max_length=80,
        )
        self.details = discord.ui.TextInput(
            label=str(category_spec.get("details_label", "Describe tu solicitud"))[:45],
            style=discord.TextStyle.paragraph,
            placeholder="Explica tu solicitud con el contexto necesario...",
            required=True,
            min_length=10,
            max_length=1500,
        )
        self.add_item(self.character)
        self.add_item(self.details)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            channel = await self.manager.create_ticket(
                interaction=interaction,
                category_spec=self.category_spec,
                character=str(self.character.value).strip(),
                details=str(self.details.value).strip(),
            )
            await interaction.followup.send(
                f"✅ Tu solicitud está creada: {channel.mention}", ephemeral=True
            )
        except Exception as exc:
            log.exception("No se pudo crear ticket")
            await interaction.followup.send(
                f"No se pudo crear el ticket: `{type(exc).__name__}: {exc}`. Contacta con dirección.",
                ephemeral=True,
            )


class TicketCloseConfirmView(discord.ui.View):
    def __init__(self, manager: "TicketSystem", ticket_id: int) -> None:
        super().__init__(timeout=60)
        self.manager = manager
        self.ticket_id = ticket_id
        yes = discord.ui.Button(
            label="Confirmar cierre", style=discord.ButtonStyle.danger
        )
        no = discord.ui.Button(
            label="Cancelar", style=discord.ButtonStyle.secondary
        )
        yes.callback = self.confirm
        no.callback = self.cancel
        self.add_item(yes)
        self.add_item(no)

    async def confirm(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            result = await self.manager.close_ticket(self.ticket_id, interaction.user)
            await interaction.followup.send(result, ephemeral=True)
        except Exception as exc:
            log.exception("Error cerrando ticket %s", self.ticket_id)
            await interaction.followup.send(
                f"No se pudo cerrar: `{type(exc).__name__}: {exc}`",
                ephemeral=True,
            )

    async def cancel(self, interaction: discord.Interaction) -> None:
        await interaction.response.edit_message(
            content="Cierre cancelado.", view=None
        )


class TicketControlsView(discord.ui.View):
    def __init__(self, manager: "TicketSystem", ticket_id: int) -> None:
        super().__init__(timeout=None)
        self.manager = manager
        self.ticket_id = ticket_id

        claim = discord.ui.Button(
            label="Reclamar", emoji="🙋", style=discord.ButtonStyle.primary,
            custom_id=f"sn_ticket:claim:{ticket_id}",
        )
        escalate = discord.ui.Button(
            label="Escalar", emoji="⬆️", style=discord.ButtonStyle.secondary,
            custom_id=f"sn_ticket:escalate:{ticket_id}",
        )
        close = discord.ui.Button(
            label="Cerrar", emoji="🔒", style=discord.ButtonStyle.danger,
            custom_id=f"sn_ticket:close:{ticket_id}",
        )
        claim.callback = self.claim_callback
        escalate.callback = self.escalate_callback
        close.callback = self.close_callback
        self.add_item(claim)
        self.add_item(escalate)
        self.add_item(close)

    async def claim_callback(self, interaction: discord.Interaction) -> None:
        await self.manager.claim_ticket(interaction, self.ticket_id)

    async def escalate_callback(self, interaction: discord.Interaction) -> None:
        await self.manager.escalate_ticket(interaction, self.ticket_id)

    async def close_callback(self, interaction: discord.Interaction) -> None:
        ticket = self.manager.store.get_ticket(self.ticket_id)
        if not ticket or ticket["status"] != "open":
            await interaction.response.send_message(
                "Este ticket ya está cerrado.", ephemeral=True
            )
            return
        if not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(
                "No se pudo verificar tu usuario en el servidor.", ephemeral=True
            )
            return
        is_opener = interaction.user.id == int(ticket["opener_id"])
        is_support = self.manager.is_support(
            interaction.user, ticket["category_key"]
        )
        if not is_opener and not is_support:
            await interaction.response.send_message(
                "Solo quien abrió el ticket o el equipo autorizado puede cerrarlo.",
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            "¿Confirmas que deseas cerrar esta solicitud? Se generará una transcripción HTML.",
            view=TicketCloseConfirmView(self.manager, self.ticket_id),
            ephemeral=True,
        )


class TicketSystem(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.store = TicketStore()
        self.views_restored = False

    async def cog_load(self) -> None:
        # Vista del panel persistente. Las vistas de tickets abiertos se restauran en on_ready.
        self.bot.add_view(TicketPanelView(self))

    async def cog_unload(self) -> None:
        self.store.conn.close()

    async def restore_views(self) -> None:
        if self.views_restored:
            return
        for guild in self.bot.guilds:
            for row in self.store.active_tickets(guild.id):
                try:
                    self.bot.add_view(
                        TicketControlsView(self, int(row["id"])),
                        message_id=int(row["control_message_id"]),
                    )
                except (ValueError, discord.HTTPException):
                    log.exception("No se pudo restaurar la vista del ticket %s", row["id"])
        self.views_restored = True

    def get_category_spec(self, key: str) -> dict[str, Any] | None:
        return next(
            (item for item in ticket_cfg().get("categories", []) if item.get("key") == key),
            None,
        )

    def configured_roles(
        self, guild: discord.Guild, role_keys: list[str]
    ) -> list[discord.Role]:
        result: list[discord.Role] = []
        for key in role_keys:
            name = role_name_for_key(key)
            role = discord.utils.get(guild.roles, name=name) if name else None
            if role and role not in result:
                result.append(role)
        return result

    def is_support(
        self, member: discord.Member, category_key: str | None = None
    ) -> bool:
        spec = self.get_category_spec(category_key) if category_key else None
        role_keys = (spec or {}).get("support_roles") or ticket_cfg().get("support_roles", [])
        if member.id == member.guild.owner_id:
            return True
        role_ids = {role.id for role in self.configured_roles(member.guild, role_keys)}
        return any(role.id in role_ids for role in member.roles)

    def is_founder_or_owner(self, interaction: discord.Interaction) -> bool:
        if interaction.guild is None:
            return False
        founder_id = int(getattr(config, "FOUNDER_USER_ID", 0) or 0)
        return interaction.user.id == interaction.guild.owner_id or (
            founder_id != 0 and interaction.user.id == founder_id
        )

    def support_overwrites(
        self, guild: discord.Guild, role_keys: list[str]
    ) -> dict[Any, discord.PermissionOverwrite]:
        overwrites: dict[Any, discord.PermissionOverwrite] = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False)
        }
        allow = discord.PermissionOverwrite(
            view_channel=True, read_message_history=True, send_messages=True,
            embed_links=True, attach_files=True, add_reactions=True,
        )
        for role in self.configured_roles(guild, role_keys):
            overwrites[role] = allow
        if guild.me:
            overwrites[guild.me] = discord.PermissionOverwrite(
                view_channel=True, read_message_history=True, send_messages=True,
                embed_links=True, attach_files=True, manage_messages=True,
            )
        return overwrites

    async def ensure_support_layout(
        self, guild: discord.Guild
    ) -> tuple[discord.TextChannel, discord.TextChannel, discord.CategoryChannel, discord.CategoryChannel]:
        cfg = ticket_cfg()
        support_roles = cfg.get("support_roles", [])

        panel_category = discord.utils.get(
            guild.categories, name=cfg.get("panel_category", "🎫 CENTRO DE ATENCIÓN")
        )
        if panel_category is None:
            panel_category = await guild.create_category(
                cfg.get("panel_category", "🎫 CENTRO DE ATENCIÓN"),
                overwrites={
                    guild.default_role: discord.PermissionOverwrite(view_channel=True)
                },
                reason="SILENT NIGHT | Configuración del centro de tickets",
            )

        panel_overwrites = {
            guild.default_role: discord.PermissionOverwrite(
                view_channel=True, read_message_history=True, send_messages=False
            )
        }
        if guild.me:
            panel_overwrites[guild.me] = discord.PermissionOverwrite(
                view_channel=True, read_message_history=True, send_messages=True,
                embed_links=True, manage_messages=True,
            )
        panel_channel = discord.utils.get(
            guild.text_channels, name=cfg.get("panel_channel", "crear-ticket")
        )
        if panel_channel is None:
            panel_channel = await guild.create_text_channel(
                cfg.get("panel_channel", "crear-ticket"),
                category=panel_category,
                overwrites=panel_overwrites,
                topic="Panel oficial para abrir solicitudes a Silent Night.",
                reason="SILENT NIGHT | Panel de tickets",
            )
        else:
            await panel_channel.edit(
                category=panel_category, overwrites=panel_overwrites
            )

        log_overwrites = self.support_overwrites(guild, support_roles)
        log_channel = discord.utils.get(
            guild.text_channels, name=cfg.get("log_channel", "ticket-logs")
        )
        if log_channel is None:
            log_channel = await guild.create_text_channel(
                cfg.get("log_channel", "ticket-logs"),
                category=panel_category,
                overwrites=log_overwrites,
                topic="Registro privado de tickets, cierres y transcripciones.",
                reason="SILENT NIGHT | Registro de tickets",
            )
        else:
            await log_channel.edit(
                category=panel_category, overwrites=log_overwrites
            )

        all_support_keys = set(support_roles)
        for item in cfg.get("categories", []):
            all_support_keys.update(item.get("support_roles", []))
        open_overwrites = self.support_overwrites(guild, list(all_support_keys))

        open_category = discord.utils.get(
            guild.categories, name=cfg.get("open_category", "🎫 TICKETS ABIERTOS")
        )
        if open_category is None:
            open_category = await guild.create_category(
                cfg.get("open_category", "🎫 TICKETS ABIERTOS"),
                overwrites=open_overwrites,
                reason="SILENT NIGHT | Categoría de tickets abiertos",
            )
        else:
            await open_category.edit(overwrites=open_overwrites)

        closed_category = discord.utils.get(
            guild.categories, name=cfg.get("closed_category", "🗄️ TICKETS CERRADOS")
        )
        if closed_category is None:
            closed_category = await guild.create_category(
                cfg.get("closed_category", "🗄️ TICKETS CERRADOS"),
                overwrites=open_overwrites,
                reason="SILENT NIGHT | Categoría de tickets cerrados",
            )
        else:
            await closed_category.edit(overwrites=open_overwrites)

        return panel_channel, log_channel, open_category, closed_category

    async def setup_panel(self, guild: discord.Guild) -> str:
        panel_channel, _, _, _ = await self.ensure_support_layout(guild)
        cfg = ticket_cfg()
        brand = getattr(config, "BRAND_COLOR", "#641D2B")
        embed = discord.Embed(
            title=cfg.get("brand_title", "🌑 SILENT NIGHT | CENTRO DE ATENCIÓN"),
            description=cfg.get(
                "brand_description",
                "Selecciona un departamento para abrir una solicitud.",
            ),
            colour=discord.Colour.from_str(brand),
        )
        choices = [
            f"{item.get('emoji', '🎫')} **{item['label']}** — {item.get('description', '')}"
            for item in cfg.get("categories", [])[:15]
        ]
        embed.add_field(
            name="Departamentos disponibles",
            value="\n".join(choices) or "No hay categorías configuradas.",
            inline=False,
        )
        embed.set_footer(text="SILENT NIGHT | Sistema privado de solicitudes")

        old_id = self.store.get_setting(guild.id, "panel_message_id")
        message = None
        if old_id:
            try:
                message = await panel_channel.fetch_message(int(old_id))
            except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                message = None
        view = TicketPanelView(self)
        if message:
            await message.edit(embed=embed, view=view)
            action = "Panel actualizado"
        else:
            message = await panel_channel.send(embed=embed, view=view)
            action = "Panel publicado"
        self.store.set_setting(guild.id, "panel_message_id", str(message.id))
        return (
            f"{action} en {panel_channel.mention}. También se prepararon "
            "las categorías y el canal de registros."
        )

    async def create_ticket(
        self,
        interaction: discord.Interaction,
        category_spec: dict[str, Any],
        character: str,
        details: str,
    ) -> discord.TextChannel:
        guild = interaction.guild
        if guild is None or not isinstance(interaction.user, discord.Member):
            raise RuntimeError("Los tickets solo se pueden abrir dentro del servidor.")

        cfg = ticket_cfg()
        max_open = int(cfg.get("max_open_per_user", 2))
        if self.store.open_count(guild.id, interaction.user.id) >= max_open:
            raise RuntimeError(f"Ya tienes el máximo de tickets abiertos ({max_open}).")

        _, log_channel, open_category, _ = await self.ensure_support_layout(guild)
        cur = self.store.execute(
            "INSERT INTO tickets(guild_id, opener_id, category_key, category_label, status, created_at) "
            "VALUES(?,?,?,?, 'creating', ?)",
            (
                guild.id, interaction.user.id, category_spec["key"],
                category_spec["label"], utc_now(),
            ),
        )
        ticket_id = int(cur.lastrowid)
        channel_name = f"ticket-{ticket_id:04d}-{safe_slug(interaction.user.display_name)}"[:95]

        role_keys = category_spec.get("support_roles") or cfg.get("support_roles", [])
        all_support_keys = set(cfg.get("support_roles", []))
        for item in cfg.get("categories", []):
            all_support_keys.update(item.get("support_roles", []))

        overwrites: dict[Any, discord.PermissionOverwrite] = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False)
        }
        staff_allow = discord.PermissionOverwrite(
            view_channel=True, read_message_history=True, send_messages=True,
            embed_links=True, attach_files=True, add_reactions=True,
        )
        staff_deny = discord.PermissionOverwrite(view_channel=False)
        for key in all_support_keys:
            role_name = role_name_for_key(key)
            role = discord.utils.get(guild.roles, name=role_name) if role_name else None
            if role:
                overwrites[role] = staff_allow if key in role_keys else staff_deny

        overwrites[interaction.user] = discord.PermissionOverwrite(
            view_channel=True, read_message_history=True, send_messages=True,
            attach_files=True, embed_links=True, add_reactions=True,
        )
        if guild.me:
            overwrites[guild.me] = discord.PermissionOverwrite(
                view_channel=True, read_message_history=True, send_messages=True,
                manage_channels=True, manage_messages=True,
                attach_files=True, embed_links=True,
            )

        channel = await guild.create_text_channel(
            name=channel_name,
            category=open_category,
            topic=(
                f"SN-TICKET:{ticket_id} | opener:{interaction.user.id} "
                f"| category:{category_spec['key']}"
            ),
            overwrites=overwrites,
            reason=f"SILENT NIGHT | Ticket #{ticket_id}",
        )
        self.store.execute(
            "UPDATE tickets SET channel_id=?, status='open' WHERE id=?",
            (channel.id, ticket_id),
        )

        embed = discord.Embed(
            title=f"🎫 Solicitud #{ticket_id:04d} | {category_spec['label']}",
            description=(
                f"**Solicitante:** {interaction.user.mention}\n"
                f"**Personaje:** {discord.utils.escape_markdown(character)}\n\n"
                f"**Descripción**\n{discord.utils.escape_markdown(details)}"
            ),
            colour=discord.Colour.from_str(getattr(config, "BRAND_COLOR", "#641D2B")),
            timestamp=datetime.now(timezone.utc),
        )
        embed.add_field(name="Estado", value="🟢 Abierto", inline=True)
        embed.add_field(name="Responsable", value="Sin asignar", inline=True)
        embed.set_footer(text="SILENT NIGHT | Sistema de tickets")

        view = TicketControlsView(self, ticket_id)
        control_message = await channel.send(
            content=f"{interaction.user.mention} · Tu solicitud ha sido creada. El equipo autorizado podrá atenderte aquí.",
            embed=embed,
            view=view,
            allowed_mentions=discord.AllowedMentions(
                users=True, roles=False, everyone=False
            ),
        )
        self.store.execute(
            "UPDATE tickets SET control_message_id=? WHERE id=?",
            (control_message.id, ticket_id),
        )
        log_embed = discord.Embed(
            title=f"🎫 Nuevo ticket #{ticket_id:04d}",
            description=(
                f"**Categoría:** {category_spec['label']}\n"
                f"**Usuario:** {interaction.user.mention}\n"
                f"**Canal:** {channel.mention}"
            ),
            colour=discord.Colour.green(),
            timestamp=datetime.now(timezone.utc),
        )
        try:
            await log_channel.send(embed=log_embed)
        except discord.HTTPException:
            log.exception("No se pudo publicar el log de creación del ticket %s", ticket_id)
        return channel

    async def claim_ticket(
        self, interaction: discord.Interaction, ticket_id: int
    ) -> None:
        ticket = self.store.get_ticket(ticket_id)
        if not ticket or ticket["status"] != "open":
            await interaction.response.send_message(
                "Este ticket ya no está abierto.", ephemeral=True
            )
            return
        if not isinstance(interaction.user, discord.Member) or not self.is_support(
            interaction.user, ticket["category_key"]
        ):
            await interaction.response.send_message(
                "No tienes permisos para reclamar este ticket.", ephemeral=True
            )
            return
        if ticket["claimed_by"]:
            await interaction.response.send_message(
                f"Este ticket ya está reclamado por <@{ticket['claimed_by']}>.",
                ephemeral=True,
            )
            return
        self.store.execute(
            "UPDATE tickets SET claimed_by=? WHERE id=?",
            (interaction.user.id, ticket_id),
        )
        await interaction.response.send_message(
            f"🙋 {interaction.user.mention} se ha hecho responsable de este ticket."
        )

    async def escalate_ticket(
        self, interaction: discord.Interaction, ticket_id: int
    ) -> None:
        ticket = self.store.get_ticket(ticket_id)
        if not ticket or ticket["status"] != "open":
            await interaction.response.send_message(
                "Este ticket ya no está abierto.", ephemeral=True
            )
            return
        if not isinstance(interaction.user, discord.Member) or not self.is_support(
            interaction.user, ticket["category_key"]
        ):
            await interaction.response.send_message(
                "Solo el equipo autorizado puede escalar tickets.", ephemeral=True
            )
            return
        self.store.execute(
            "UPDATE tickets SET escalated=1 WHERE id=?", (ticket_id,)
        )
        guild = interaction.guild
        if guild:
            log_channel = discord.utils.get(
                guild.text_channels,
                name=ticket_cfg().get("log_channel", "ticket-logs"),
            )
            if log_channel:
                await log_channel.send(
                    f"⬆️ **Ticket #{ticket_id:04d} escalado** por "
                    f"{interaction.user.mention}. Canal: <#{ticket['channel_id']}>"
                )
        await interaction.response.send_message("⬆️ Ticket escalado a dirección.")

    async def add_member(
        self, interaction: discord.Interaction, user: discord.Member
    ) -> None:
        if interaction.guild is None or not isinstance(
            interaction.channel, discord.TextChannel
        ):
            await interaction.response.send_message(
                "Usa este comando dentro de un canal de ticket.", ephemeral=True
            )
            return
        ticket = self.store.get_by_channel(interaction.channel.id)
        if not ticket or ticket["status"] != "open":
            await interaction.response.send_message(
                "Este canal no contiene un ticket abierto.", ephemeral=True
            )
            return
        if not isinstance(interaction.user, discord.Member) or not self.is_support(
            interaction.user, ticket["category_key"]
        ):
            await interaction.response.send_message(
                "Solo el equipo de soporte puede añadir participantes.", ephemeral=True
            )
            return
        if user.bot:
            await interaction.response.send_message(
                "No se pueden añadir bots como solicitantes.", ephemeral=True
            )
            return
        await interaction.channel.set_permissions(
            user,
            view_channel=True, read_message_history=True, send_messages=True,
            attach_files=True, embed_links=True,
            reason=f"SILENT NIGHT | Añadido al ticket #{ticket['id']}",
        )
        self.store.execute(
            "INSERT OR IGNORE INTO ticket_members(ticket_id,user_id,added_by,added_at) VALUES(?,?,?,?)",
            (ticket["id"], user.id, interaction.user.id, utc_now()),
        )
        await interaction.response.send_message(
            f"{user.mention} ha sido añadido al ticket."
        )

    async def make_transcript(
        self, channel: discord.TextChannel, ticket_id: int
    ) -> tuple[bytes, Path | None, int]:
        limit = int(ticket_cfg().get("transcript_message_limit", 3000))
        messages: list[discord.Message] = []
        async for message in channel.history(limit=limit, oldest_first=True):
            messages.append(message)

        rows: list[str] = []
        for message in messages:
            author = html.escape(str(message.author))
            timestamp = message.created_at.astimezone(timezone.utc).strftime(
                "%Y-%m-%d %H:%M:%S UTC"
            )
            content = html.escape(message.content or "").replace("\n", "<br>")
            attachments = "".join(
                '<p class="attachment">📎 '
                f'<a href="{html.escape(attachment.url, quote=True)}">'
                f'{html.escape(attachment.filename)}</a></p>'
                for attachment in message.attachments
            )
            embeds = ""
            for item in message.embeds:
                title = html.escape(item.title or "")
                description = html.escape(item.description or "").replace("\n", "<br>")
                if title or description:
                    embeds += (
                        f'<div class="embed"><strong>{title}</strong>'
                        f'<p>{description}</p></div>'
                    )
            rows.append(
                '<article class="message"><div class="meta">'
                f'<strong>{author}</strong><time>{timestamp}</time></div>'
                f'<div class="content">{content}</div>{attachments}{embeds}</article>'
            )

        document = f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Silent Night | Ticket #{ticket_id:04d}</title>
<style>
:root{{--bg:#1e1f22;--panel:#2b2d31;--text:#dbdee1;--muted:#949ba4;--accent:#8b2638}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--text);font:15px system-ui,Segoe UI,sans-serif}}
header{{padding:28px;background:#111214;border-bottom:3px solid var(--accent)}}h1{{margin:0 0 8px;font-size:22px}}header p{{color:var(--muted);margin:4px 0}}
main{{max-width:1000px;margin:24px auto;padding:0 16px}}.message{{background:var(--panel);padding:14px 16px;border-radius:8px;margin:10px 0}}
.meta{{display:flex;justify-content:space-between;gap:12px;margin-bottom:8px}}time{{color:var(--muted);font-size:12px}}.content{{line-height:1.55;overflow-wrap:anywhere}}
.attachment a{{color:#8ea8ff}}.embed{{border-left:4px solid var(--accent);padding:8px 12px;background:#232428;margin-top:8px}}
footer{{max-width:1000px;margin:30px auto;color:var(--muted);padding:0 16px;font-size:12px}}
</style></head><body><header><h1>🌑 SILENT NIGHT | Ticket #{ticket_id:04d}</h1>
<p>Canal: #{html.escape(channel.name)}</p><p>Mensajes exportados: {len(messages)}</p></header>
<main>{''.join(rows)}</main><footer>Transcripción generada por SILENT NIGHT. Contenido privado del servidor.</footer></body></html>""".encode("utf-8")

        path: Path | None = None
        if ticket_cfg().get("save_transcripts_locally", True):
            TRANSCRIPTS_DIR.mkdir(parents=True, exist_ok=True)
            path = TRANSCRIPTS_DIR / f"ticket-{ticket_id:04d}.html"
            path.write_bytes(document)
        return document, path, len(messages)

    async def close_ticket(
        self, ticket_id: int, closer: discord.abc.User
    ) -> str:
        ticket = self.store.get_ticket(ticket_id)
        if not ticket or ticket["status"] != "open":
            return "Este ticket ya está cerrado o no existe."
        guild = self.bot.get_guild(int(ticket["guild_id"]))
        if guild is None:
            return "No se pudo localizar el servidor del ticket."
        channel = guild.get_channel(int(ticket["channel_id"]))
        if not isinstance(channel, discord.TextChannel):
            return "No se pudo localizar el canal del ticket."

        data, path, message_count = await self.make_transcript(channel, ticket_id)
        cfg = ticket_cfg()
        log_channel = discord.utils.get(
            guild.text_channels, name=cfg.get("log_channel", "ticket-logs")
        )
        if cfg.get("upload_transcripts_to_discord", True) and log_channel:
            try:
                await log_channel.send(
                    content=(
                        f"📄 Transcripción del ticket **#{ticket_id:04d}** "
                        f"· Cerrado por {closer.mention}."
                    ),
                    file=discord.File(
                        io.BytesIO(data),
                        filename=f"ticket-{ticket_id:04d}-transcripcion.html",
                    ),
                )
            except discord.HTTPException:
                log.exception("No se pudo subir la transcripción del ticket %s", ticket_id)

        _, _, _, closed_category = await self.ensure_support_layout(guild)
        opener = guild.get_member(int(ticket["opener_id"]))
        if opener and cfg.get("closed_channel_read_only_for_opener", True):
            await channel.set_permissions(
                opener,
                view_channel=True, read_message_history=True, send_messages=False,
                reason=f"SILENT NIGHT | Ticket #{ticket_id} cerrado",
            )

        if cfg.get("keep_closed_channel", True):
            await channel.edit(
                name=f"cerrado-{channel.name}"[:100],
                category=closed_category,
                topic=f"SN-TICKET:{ticket_id} | CERRADO | por:{closer.id}",
                reason=f"SILENT NIGHT | Cierre de ticket #{ticket_id}",
            )
        else:
            await channel.delete(
                reason=f"SILENT NIGHT | Cierre y eliminación de ticket #{ticket_id}"
            )

        self.store.execute(
            "UPDATE tickets SET status='closed', closed_at=?, closed_by=?, transcript_path=? WHERE id=?",
            (utc_now(), closer.id, str(path) if path else None, ticket_id),
        )
        if log_channel:
            try:
                await log_channel.send(
                    f"🔒 Ticket **#{ticket_id:04d}** cerrado por {closer.mention}. "
                    f"Mensajes transcritos: **{message_count}**."
                )
            except discord.HTTPException:
                log.exception("No se pudo registrar el cierre del ticket %s", ticket_id)
        if cfg.get("keep_closed_channel", True):
            await channel.send(
                f"🔒 Esta solicitud ha sido cerrada por {closer.mention}. "
                "La transcripción se ha generado."
            )
        return (
            f"Ticket #{ticket_id:04d} cerrado. "
            f"Transcripción generada con {message_count} mensajes."
        )

    @app_commands.command(
        name="sn_ticket_setup",
        description="Crea o actualiza el panel y las categorías de tickets.",
    )
    @app_commands.guild_only()
    @app_commands.guilds(GUILD_REF) if GUILD_REF is not None else (lambda f: f)
    async def ticket_setup(self, interaction: discord.Interaction) -> None:
        if not self.is_founder_or_owner(interaction):
            await interaction.response.send_message(
                "Solo Founder o propietario puede configurar los tickets.", ephemeral=True
            )
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            result = await self.setup_panel(interaction.guild)
            await interaction.followup.send("✅ " + result, ephemeral=True)
        except Exception as exc:
            log.exception("Error configurando el sistema de tickets")
            await interaction.followup.send(
                f"Error configurando tickets: `{type(exc).__name__}: {exc}`",
                ephemeral=True,
            )

    @app_commands.command(
        name="sn_ticket_stats",
        description="Muestra estadísticas del sistema de tickets.",
    )
    @app_commands.guild_only()
    @app_commands.guilds(GUILD_REF) if GUILD_REF is not None else (lambda f: f)
    async def ticket_stats(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(
                "Comando disponible dentro del servidor.", ephemeral=True
            )
            return
        if not self.is_support(interaction.user):
            await interaction.response.send_message(
                "No tienes permiso para consultar las estadísticas.", ephemeral=True
            )
            return
        rows = self.store.conn.execute(
            "SELECT status, COUNT(*) AS n FROM tickets WHERE guild_id=? GROUP BY status",
            (interaction.guild.id,),
        ).fetchall()
        counts = {str(row["status"]): int(row["n"]) for row in rows}
        embed = discord.Embed(
            title="🌑 SILENT NIGHT | TICKETS",
            colour=discord.Colour.from_str(getattr(config, "BRAND_COLOR", "#641D2B")),
        )
        embed.add_field(name="Abiertos", value=str(counts.get("open", 0)), inline=True)
        embed.add_field(name="Cerrados", value=str(counts.get("closed", 0)), inline=True)
        embed.add_field(name="En creación", value=str(counts.get("creating", 0)), inline=True)
        embed.set_footer(text="Estadísticas del sistema local SQLite")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(
        name="sn_ticket_add",
        description="Añade un miembro a un ticket abierto.",
    )
    @app_commands.guild_only()
    @app_commands.guilds(GUILD_REF) if GUILD_REF is not None else (lambda f: f)
    async def ticket_add(
        self, interaction: discord.Interaction, usuario: discord.Member
    ) -> None:
        await self.add_member(interaction, usuario)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(TicketSystem(bot))
