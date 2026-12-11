# SILENT NIGHT — Bot configurable + sistema de tickets

Proyecto de SILENT NIGHT para administrar la estructura de Discord y ofrecer un sistema de atención basado en tickets privados. Está construido con `discord.py`, SQLite y transcripciones HTML.

## Características del bot

- Sincronización declarativa de roles, categorías y canales desde `config.py`.
- Vista previa y aplicación de la estructura mediante comandos slash.
- Mensajes-guía en canales.
- Gestión local del estado de sincronización.

## Características del sistema de tickets

- Panel con selección de departamento.
- Formulario de apertura.
- Creación de un canal privado por solicitud.
- Permisos para quien abre el ticket y los roles de soporte.
- Acciones para reclamar, escalar y cerrar tickets.
- Confirmación antes del cierre.
- Persistencia de tickets y participantes en SQLite.
- Transcripciones HTML al cerrar.
- Restauración de vistas persistentes al reiniciar el bot.
- Límite configurable de tickets abiertos por usuario.

## Departamentos iniciales

Los departamentos se configuran en `TICKET_SETTINGS` dentro de `config.py`:

- Reclutamiento.
- Asuntos internos.
- Ascensos y rangos.
- Finanzas y negocios.
- Contacto con dirección.
- Soporte de Discord.

Puedes modificar etiquetas, emojis, descripciones, roles de soporte y campos de formulario desde `config.py`.

## Requisitos

- Python 3.10 o posterior.
- Bot de Discord configurado en Developer Portal.
- Permisos: Manage Channels, View Channels, Send Messages, Read Message History, Embed Links, Attach Files y Manage Messages cuando se usen transcripciones o mensajes fijados.
- Rol del bot por encima de los roles que administra.

## Instalación en Windows

1. Clona o descarga este repositorio.
2. Ejecuta `instalar.bat`.
3. Copia `.env.example` como `.env`.
4. Completa `DISCORD_TOKEN` y `GUILD_ID`.
5. Configura `FOUNDER_USER_ID` en `config.py`.
6. Ejecuta `iniciar.bat`.

Instalación manual desde CMD:

```bat
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python main.py
```

## Comandos principales

| Comando | Función |
|---|---|
| `/sn_preview` | Previsualiza cambios de configuración. |
| `/sn_apply` | Aplica la estructura definida. |
| `/sn_status` | Consulta el estado del sincronizador. |
| `/sn_reload` | Recarga `config.py`. |
| `/sn_ticket_setup` | Crea o actualiza el panel y las categorías de tickets. |
| `/sn_ticket_stats` | Muestra estadísticas de tickets. |
| `/sn_ticket_add` | Añade un participante autorizado a un ticket. |

## Datos locales

- `state.json`: estado de los elementos de Discord administrados por el bot.
- `tickets.sqlite3`: base de datos de tickets.
- `transcripts/`: transcripciones HTML.
- `bot.log`: registro de ejecución.

No se incluyen en el repositorio porque contienen estado operativo o conversaciones privadas. Se generan localmente al ejecutar el bot.

## Seguridad y privacidad

- Nunca subas `.env` ni tokens de Discord.
- No publiques la base de datos ni las transcripciones: pueden contener conversaciones privadas e IDs de usuario.
- Mantén `ticket-logs` restringido al personal autorizado.
- Si un token ha sido compartido, regénéralo en Discord Developer Portal.
- Mantén el repositorio privado durante el desarrollo.

## Licencia

No se incluye una licencia de código abierto. Todos los derechos permanecen reservados por defecto.
