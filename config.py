"""CONFIGURACIÓN ÚNICA DE SILENT NIGHT.

Edita este archivo para cambiar roles, categorías, canales, permisos y mensajes.
Después ejecuta /sn_apply en Discord. No necesitas tocar main.py.
"""

# ---------------------------------------------------------------------------
# AJUSTES GENERALES
# ---------------------------------------------------------------------------
SERVER_NAME = "SILENT NIGHT"
BRAND_COLOR = "#641D2B"
FOUNDER_USER_ID = 0  # Configura tu ID de Discord localmente.  # Sustituye 0 por tu ID de Discord para asignarte FOUNDER.

# False: solo aplica cambios cuando uses /sn_apply.
# True: aplica automáticamente config.py al conectar el bot.
AUTO_APPLY_ON_STARTUP = False

# Si eliminas un elemento de esta configuración:
# False = no borra el elemento antiguo.
# True = borra SOLO los elementos que este sistema tenga registrados en state.json.
DELETE_REMOVED_MANAGED = False

PUBLISH_GUIDES = True
PIN_GUIDES = True
UPDATE_GUIDES_IN_PLACE = True

# ---------------------------------------------------------------------------
# ROLES
# key es el identificador interno. name es el nombre que verás en Discord.
# permissions queda vacío por seguridad. Evita conceder Administrator.
# ---------------------------------------------------------------------------
ROLES = [
    {"key": "FOUNDER", "name": "FOUNDER", "color": "#641D2B", "hoist": True, "mentionable": False, "permissions": []},
    {"key": "UNDERBOSS", "name": "UNDERBOSS", "color": "#81283A", "hoist": True, "mentionable": False, "permissions": []},
    {"key": "CONSIGLIERE", "name": "CONSIGLIERE", "color": "#A33A4B", "hoist": True, "mentionable": False, "permissions": []},
    {"key": "CAPOREGIME", "name": "CAPOREGIME", "color": "#777777", "hoist": True, "mentionable": False, "permissions": []},
    {"key": "SOLDIER", "name": "SOLDIER", "color": "#A7A7A7", "hoist": True, "mentionable": False, "permissions": []},
    {"key": "ASSOCIATE", "name": "ASSOCIATE", "color": "#8B817F", "hoist": False, "mentionable": False, "permissions": []},
    {"key": "RECRUIT", "name": "RECRUIT", "color": "#B4A9A7", "hoist": False, "mentionable": False, "permissions": []},
    {"key": "STAFF", "name": "STAFF", "color": "#5865F2", "hoist": True, "mentionable": False, "permissions": []},
    {"key": "BOTS", "name": "BOTS", "color": "#454545", "hoist": False, "mentionable": False, "permissions": []},
]

# Orden visual deseado, de arriba hacia abajo. El rol propio del bot debe estar
# por encima de todos estos roles en Ajustes del servidor > Roles.
ROLE_ORDER = ["FOUNDER", "UNDERBOSS", "CONSIGLIERE", "CAPOREGIME", "SOLDIER", "ASSOCIATE", "RECRUIT", "STAFF", "BOTS"]

# Grupos reutilizables para controlar visibilidad y escritura de canales.
ROLE_GROUPS = {
    "management": ["FOUNDER", "UNDERBOSS", "CONSIGLIERE"],
    "leadership": ["FOUNDER", "UNDERBOSS"],
    "members": ["FOUNDER", "UNDERBOSS", "CONSIGLIERE", "CAPOREGIME", "SOLDIER", "ASSOCIATE", "RECRUIT"],
    "official": ["FOUNDER", "UNDERBOSS", "CONSIGLIERE", "CAPOREGIME", "SOLDIER"],
    "finance": ["FOUNDER", "UNDERBOSS", "CONSIGLIERE"],
    "logistics": ["FOUNDER", "UNDERBOSS", "CONSIGLIERE", "CAPOREGIME", "SOLDIER"],
    "recruitment": ["FOUNDER", "UNDERBOSS", "CONSIGLIERE", "RECRUIT"],
    "staff": ["FOUNDER", "STAFF"],
    "everyone": ["@everyone"],
}

# ---------------------------------------------------------------------------
# CONSTRUCTORES PARA DEFINIR CANALES SIN TOCAR main.py
# ---------------------------------------------------------------------------
def T(key, name, guide, *, topic="", access=None, write=None, slowmode=0):
    return {
        "key": key, "name": name, "type": "text",
        "topic": topic or f"{name} | SILENT NIGHT",
        "guide": guide, "access": access, "write": write,
        "slowmode": slowmode,
    }


def V(key, name, guide, *, access=None, user_limit=0):
    return {
        "key": key, "name": name, "type": "voice",
        "topic": name, "guide": guide, "access": access,
        "write": None, "user_limit": user_limit,
    }


def CAT(key, name, access, write, channels):
    return {"key": key, "name": name, "access": access, "write": write, "channels": channels}


# ---------------------------------------------------------------------------
# ESTRUCTURA COMPLETA DEL SERVIDOR
# access: public, management, leadership, members, official, finance,
#         logistics, recruitment, staff.
# write: everyone, management, leadership, members, official, finance,
#        logistics, recruitment, staff, none.
# access/write en un canal concreto sustituyen los de su categoría.
# ---------------------------------------------------------------------------
CATEGORIES = [
    CAT("informacion", "📌 INFORMACIÓN", "public", "management", [
        T("bienvenida", "bienvenida", "Bienvenido a Silent Night. Lee la normativa, conoce nuestra identidad y consulta la jerarquía antes de participar.\n\n**WE MOVE IN SILENCE.**", write="none"),
        T("normativa", "normativa", "Consulta aquí las reglas internas de convivencia, actividad, confidencialidad y roleplay. Todos los integrantes deben conocerlas y respetar las normas oficiales de GTAHUB.", write="none"),
        T("anuncios", "anuncios", "Canal de solo lectura para anuncios de dirección: incorporaciones, ascensos, reuniones y cambios organizativos.", write="management"),
        T("preguntas-frecuentes", "preguntas-frecuentes", "Respuestas sobre ingreso, rangos, actividad, ausencias y funcionamiento general de Silent Night.", write="none"),
        T("historia", "historia-del-cartel", "Silent Night nace como una organización independiente, con una estructura basada en confianza, discreción y calidad de roleplay. Su historia evoluciona con las decisiones de sus personajes.", write="none"),
        T("jerarquia", "jerarquia", "FOUNDER → UNDERBOSS → CONSIGLIERE → CAPOREGIME → SOLDIER → ASSOCIATE → RECRUIT. Los rangos de Discord deben reflejar los cargos autorizados.", write="none"),
        T("contacto", "contacto", "Para consultas administrativas y propuestas.\n\n**Plantilla:** Usuario Discord · Personaje IC · Motivo · Descripción.", write="everyone"),
        T("identidad", "identidad-organizativa", "**Nombre:** Silent Night\n**Abreviatura:** SN\n**Lema:** We Move in Silence.\n**Principios:** lealtad, disciplina, discreción, respeto y calidad de roleplay.", write="none"),
        T("documentacion", "documentacion", "Repositorio de manuales, reglamentos, procedimientos y documentos vigentes. Dirección mantiene la documentación actualizada.", write="management"),
    ]),
    CAT("direccion", "♟️ DIRECCIÓN", "management", "management", [
        T("leadership", "leadership", "Espacio privado de coordinación del Founder, Underboss y Consigliere."),
        T("decisions", "decisions", "**Plantilla:** Fecha · Responsable · Decisión · Motivo · Personas afectadas · Estado."),
        T("internal_records", "internal-records", "Archivo restringido para fichas administrativas de integrantes. Guarda solo información de personaje y coordinación necesaria."),
        T("evaluations", "evaluations", "**Plantilla:** Integrante · Periodo · Participación · Fortalezas · Aspectos a mejorar · Resolución."),
        T("member_changes", "member-changes", "**Plantilla:** Fecha · Integrante · Cambio · Aprobado por · Observaciones."),
    ]),
    CAT("cartel", "♛ CÁRTEL", "members", "members", [
        T("comunicados_internos", "comunicados-internos", "Comunicaciones organizativas dirigidas a integrantes autorizados. Evita conversaciones informales."),
        T("registro_miembros", "registro-de-miembros", "**Ficha:** Nombre IC · Usuario Discord · Referencia de personaje · Fecha de ingreso · Rango · Responsable · Estado."),
        T("asignaciones", "asignaciones", "**Plantilla:** Responsable · Integrante asignado · Función · Departamento · Fecha · Estado · Observaciones."),
        T("rutas", "rutas", "Registro de desplazamientos relevantes de escenas de roleplay.\n\n**Plantilla:** Fecha · Actividad · Personajes · Origen IC · Destino IC · Resultado."),
        T("cobros", "cobros", "Registro de movimientos económicos ficticios realizados en GTAHUB.\n\n**Plantilla:** Fecha · Concepto · Importe del juego · Personajes · Responsable · Estado."),
        T("zonas", "zonas", "Archivo de ubicaciones de interés narrativo dentro del juego. Este registro no concede derechos territoriales.\n\n**Plantilla:** Nombre · Ubicación IC · Descripción · Estado."),
        T("incidencias", "incidencias", "**Plantilla:** Fecha · Informante · Personas involucradas · Contexto · Descripción objetiva · Evidencias IC · Estado. Separa problemas IC de OOC."),
        T("operativos", "operativos", "Archivo de actividades narrativas dentro de GTAHUB. Registra contexto, participantes, resultados y consecuencias IC, siempre respetando las reglas del servidor."),
        T("relaciones_externas", "relaciones-externas", "**Plantilla:** Contacto o grupo · Responsable · Tipo de relación · Contexto IC · Fecha · Estado."),
        T("alianzas", "alianzas", "Documenta acuerdos narrativos aprobados por dirección.\n\n**Plantilla:** Parte implicada · Responsables · Alcance IC · Fecha · Estado."),
        T("historial_decisiones", "historial-decisiones", "Archivo cronológico de decisiones relevantes de los personajes y sus consecuencias en la historia compartida."),
    ]),
    CAT("operaciones", "🔫 OPERACIONES", "official", "official", [
        T("ordenes_dia", "ordenes-del-dia", "**Plantilla:** Fecha · Responsable · Hora · Participantes · Puntos a tratar · Observaciones."),
        T("objetivos", "objetivos", "**Plantilla:** Objetivo narrativo · Descripción · Responsable · Fecha · Estado · Resultado."),
        T("vigilancia", "vigilancia", "Registra observaciones obtenidas mediante escenas e interacciones dentro del juego. No se admite metagaming.\n\n**Plantilla:** Fecha · Personaje · Contexto IC · Origen IC · Observaciones."),
        T("apoyos", "apoyos", "**Plantilla:** Solicitante · Actividad de roleplay · Fecha · Participantes necesarios · Contexto · Disponibilidad."),
        T("reportes", "reportes", "**Plantilla:** Actividad · Responsable · Fecha · Participantes · Desarrollo narrativo · Incidencias · Observaciones."),
        T("resultado_operativo", "resultado-operativo", "**Plantilla:** Actividad · Fecha · Responsable · Resultado narrativo · Objetivos alcanzados · Consecuencias IC · Conclusiones."),
    ]),
    CAT("finanzas", "💰 FINANZAS", "finance", "finance", [
        T("caja_fuerte", "caja-fuerte", "**Plantilla:** Fecha · Saldo inicial · Ingresos · Gastos · Saldo final · Responsable. Cantidades exclusivamente del juego."),
        T("gastos", "gastos", "**Plantilla:** Fecha · Concepto · Importe en GTAHUB · Responsable · Motivo · Aprobación."),
        T("beneficio", "beneficio", "**Plantilla:** Negocio IC · Fecha · Ingresos · Costes · Resultado · Responsable."),
        T("inversiones", "inversiones", "**Plantilla:** Proyecto IC · Responsable · Coste dentro del juego · Estado · Fecha · Observaciones."),
        T("entregas", "entregas", "Registro de entregas de bienes virtuales del servidor.\n\n**Plantilla:** Fecha · Concepto virtual · Cantidad · Responsable · Origen IC · Destino IC · Estado."),
        T("auditorias", "auditorias", "**Plantilla:** Periodo · Revisor · Registros examinados · Diferencias · Correcciones · Resultado."),
    ]),
    CAT("logistica", "📦 LOGÍSTICA", "logistics", "logistics", [
        T("almacen", "almacen", "**Plantilla:** Artículo virtual · Cantidad · Ubicación IC · Responsable · Estado · Fecha de actualización."),
        T("vehiculos", "vehiculos", "**Plantilla:** Modelo del juego · Matrícula IC · Propietario IC · Responsable · Estado · Ubicación IC."),
        T("armamento", "armamento", "Registro administrativo de objetos ficticios del juego. No se publicarán instrucciones de uso reales.\n\n**Plantilla:** Artículo del juego · Cantidad · Responsable · Estado."),
        T("material", "material", "**Plantilla:** Material virtual · Cantidad · Responsable · Estado · Fecha · Observaciones."),
        T("proveedores", "proveedores", "**Plantilla:** Negocio o personaje · Contacto IC · Actividad · Relación narrativa · Fecha · Estado."),
    ]),
    CAT("reclutamiento", "👥 RECLUTAMIENTO", "management", "management", [
        T("solicitudes", "solicitudes", "**SOLICITUD DE SILENT NIGHT**\nNombre IC:\nUsuario Discord:\nExperiencia en roleplay:\nDisponibilidad:\nMotivo de ingreso:\n¿Qué puedes aportar?\n\nEnviar una solicitud no garantiza la admisión. No publiques datos personales sensibles.", access="public", write="everyone", slowmode=10),
        T("entrevistas", "entrevistas", "Registro reservado de entrevistas.\n\n**Plantilla:** Candidato · Entrevistador · Fecha · Resultado · Observaciones de roleplay · Próximo paso.", access="recruitment"),
        T("evaluaciones_aspirantes", "evaluaciones", "**Plantilla:** Aspirante · Responsable · Periodo de prueba · Participación · Calidad de roleplay · Resolución.", access="management"),
        T("incorporaciones", "incorporaciones", "Publica incorporaciones aprobadas por dirección.\n\n**Plantilla:** Personaje · Fecha de ingreso · Rango inicial · Responsable.", access="management"),
    ]),
    CAT("comunidad", "💬 COMUNIDAD", "public", "everyone", [
        T("general", "general", "Espacio de conversación general. Mantén el respeto y separa los temas IC de los OOC.", write="everyone"),
        T("off_topic", "off-topic", "Conversaciones OOC, videojuegos y temas generales. No traslades conflictos entre personajes a la comunidad.", write="everyone"),
        T("memes", "memes", "Comparte memes y contenido de humor que respete a los integrantes.", write="everyone"),
        T("multimedia", "multimedia", "Comparte capturas, clips y recuerdos de GTAHUB. Respeta la privacidad de otros jugadores.", write="everyone"),
    ]),
    CAT("staff", "🛡️ STAFF", "staff", "staff", [
        T("staff_chat", "staff-chat", "Espacio privado para administrar Discord, revisar permisos y mantener documentación."),
        T("staff_logs", "staff-logs", "**Plantilla:** Fecha · Responsable · Acción · Elemento afectado · Resultado."),
        T("staff_incidencias", "staff-incidencias", "**Plantilla:** Fecha · Informante · Usuario implicado · Canal · Descripción · Evidencias Discord · Medida · Estado."),
    ]),
    CAT("voz", "🔊 VOZ", "members", "members", [
        V("voz_general", "general", "Sala de voz comunitaria para conversaciones y coordinación general.", access="members"),
        V("voz_direccion", "direccion", "Sala privada para reuniones de dirección.", access="management", user_limit=10),
        V("voz_reuniones", "reuniones", "Sala para reuniones organizativas de integrantes oficiales.", access="official", user_limit=25),
        V("voz_entrevistas", "entrevistas", "Sala privada para entrevistas con aspirantes.", access="recruitment", user_limit=5),
    ]),
]

# ---------------------------------------------------------------------------
# SISTEMA DE TICKETS | SILENT NIGHT
# Edita esta sección para personalizar el soporte sin tocar tickets.py.
# Los roles se indican mediante las claves definidas en ROLES.
# ---------------------------------------------------------------------------
TICKET_SETTINGS = {
    "enabled": True,
    "brand_title": "🌑 SILENT NIGHT | CENTRO DE ATENCIÓN",
    "brand_description": (
        "Selecciona el departamento que necesitas. Se abrirá un canal privado "
        "para que puedas explicar tu solicitud al equipo correspondiente.\n\n"
        "No abras varias solicitudes por el mismo asunto."
    ),
    "panel_category": "🎫 CENTRO DE ATENCIÓN",
    "panel_channel": "crear-ticket",
    "open_category": "🎫 TICKETS ABIERTOS",
    "closed_category": "🗄️ TICKETS CERRADOS",
    "log_channel": "ticket-logs",
    "support_roles": ["FOUNDER", "UNDERBOSS", "CONSIGLIERE", "STAFF"],
    "max_open_per_user": 2,
    "transcript_message_limit": 3000,
    "save_transcripts_locally": True,
    "upload_transcripts_to_discord": True,
    "keep_closed_channel": True,
    "closed_channel_read_only_for_opener": True,
    "categories": [
        {
            "key": "reclutamiento",
            "label": "Reclutamiento",
            "emoji": "👥",
            "description": "Solicitudes de ingreso, entrevistas y proceso de selección.",
            "support_roles": ["FOUNDER", "UNDERBOSS", "CONSIGLIERE"],
            "character_label": "Nombre de tu personaje",
            "details_label": "Cuéntanos por qué quieres ingresar",
        },
        {
            "key": "asuntos_internos",
            "label": "Asuntos internos",
            "emoji": "🛡️",
            "description": "Incidencias, consultas privadas y asuntos internos.",
            "support_roles": ["FOUNDER", "UNDERBOSS", "CONSIGLIERE"],
            "character_label": "Nombre de tu personaje",
            "details_label": "Describe el asunto con detalle",
        },
        {
            "key": "ascensos_rangos",
            "label": "Ascensos y rangos",
            "emoji": "🏅",
            "description": "Revisiones de rango, responsabilidades y evaluaciones.",
            "support_roles": ["FOUNDER", "UNDERBOSS"],
            "character_label": "Nombre de tu personaje",
            "details_label": "Explica qué revisión solicitas",
        },
        {
            "key": "finanzas_negocios",
            "label": "Finanzas y negocios",
            "emoji": "💼",
            "description": "Consultas de contabilidad y negocios ficticios de GTAHUB.",
            "support_roles": ["FOUNDER", "UNDERBOSS", "CONSIGLIERE"],
            "character_label": "Nombre de tu personaje",
            "details_label": "Describe tu consulta económica IC",
        },
        {
            "key": "direccion",
            "label": "Contacto con dirección",
            "emoji": "♟️",
            "description": "Solicitudes que requieren atención de la dirección.",
            "support_roles": ["FOUNDER", "UNDERBOSS"],
            "character_label": "Nombre de tu personaje",
            "details_label": "Explica el motivo de contacto",
        },
        {
            "key": "soporte_discord",
            "label": "Soporte de Discord",
            "emoji": "⚙️",
            "description": "Problemas de acceso, permisos o funcionamiento del Discord.",
            "support_roles": ["FOUNDER", "STAFF"],
            "character_label": "Usuario de Discord o personaje",
            "details_label": "Describe el problema técnico",
        },
    ],
}
