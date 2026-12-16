import os
import sqlite3
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler
import telebot
from telebot import types

# Configuración inicial
ADMIN_ID = 123456789  # <--- COLOCA TU ID AQUÍ
TOKEN = "9008034299:AAGQR0OMsCHAJNo8esKgcNWLPUQvN1-uCE0"

bot = telebot.TeleBot(TOKEN)


# --- SERVIDOR WEB PARA RENDER (Mantiene el bot encendido) ---
class SimpleHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Bot activo y funcionando")

def run_web_server():
    port = int(os.environ.get("PORT", 8080))
    server = HTTPServer(("0.0.0.0", port), SimpleHandler)
    print(f"🌐 Servidor web escuchando en el puerto {port}")
    server.serve_forever()


# --- BASE DE DATOS ---
def init_db():
    conn = sqlite3.connect("asamblea_vivo.db")
    cursor = conn.cursor()
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS usuarios (
            chat_id INTEGER PRIMARY KEY,
            nombre TEXT,
            apellido TEXT,
            cargo TEXT
        )
    """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS propuestas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            texto TEXT,
            estado TEXT
        )
    """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS votos (
            propuesta_id INTEGER,
            chat_id INTEGER,
            voto TEXT,
            PRIMARY KEY (propuesta_id, chat_id)
        )
    """
    )
    conn.commit()
    conn.close()


init_db()


# --- FUNCIONES ---
def get_propuesta_activa():
    conn = sqlite3.connect("asamblea_vivo.db")
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, texto FROM propuestas WHERE estado = 'activa' ORDER BY ID DESC LIMIT 1"
    )
    prop = cursor.fetchone()
    conn.close()
    return prop


def es_admin(user_id):
    return user_id == ADMIN_ID


def generar_markup(prop_id):
    markup = types.InlineKeyboardMarkup()
    markup.add(
        types.InlineKeyboardButton("👍 SÍ", callback_data=f"voto_{prop_id}_SI"),
        types.InlineKeyboardButton("👎 NO", callback_data=f"voto_{prop_id}_NO"),
    )
    markup.add(
        types.InlineKeyboardButton(
            "✋ Me abstengo", callback_data=f"voto_{prop_id}_ABSTENCION"
        )
    )
    return markup


def calcular_conteo(prop_id, texto_propuesta):
    conn = sqlite3.connect("asamblea_vivo.db")
    cursor = conn.cursor()
    cursor.execute(
        "SELECT voto, COUNT(*) FROM votos WHERE propuesta_id = ? GROUP BY voto",
        (prop_id,),
    )
    res = cursor.fetchall()
    conn.close()

    conteo = {"SI": 0, "NO": 0, "ABSTENCION": 0}
    for voto_tipo, cantidad in res:
        conteo[voto_tipo] = cantidad

    mensaje = (
        f"📢 *SESIÓN DE ASAMBLEA*\n\n"
        f"📝 *Propuesta a votación:*\n{texto_propuesta}\n\n"
        f"📊 *Resultados en tiempo real:*\n"
        f"• SÍ: {conteo['SI']}\n"
        f"• NO: {conteo['NO']}\n"
        f"• Me abstengo: {conteo['ABSTENCION']}\n\n"
        f"Total de votos registrados: {sum(conteo.values())}"
    )
    return mensaje


# --- COMANDOS USUARIO ---
@bot.message_handler(commands=["start"])
def enviar_bienvenida(message):
    chat_id = message.chat.id
    conn = sqlite3.connect("asamblea_vivo.db")
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM usuarios WHERE chat_id = ?", (chat_id,))
    usuario = cursor.fetchone()
    conn.close()

    if not usuario:
        msg = bot.send_message(
            chat_id,
            "👋 Bienvenido a la Asamblea Virtual.\n\n"
            "Para participar, primero regístrate.\n\n"
            "Escribe tus **Nombres y Apellidos**:",
            parse_mode="Markdown",
        )
        bot.register_next_step_handler(msg, solicitar_cargo)
    else:
        abrir_votacion(message)


def solicitar_cargo(message):
    nombre_completo = message.text.strip()
    msg = bot.send_message(
        message.chat.id,
        f"Registrado: *{nombre_completo}*.\n\nAhora, escribe tu **Cargo o Función**:",
        parse_mode="Markdown",
    )
    bot.register_next_step_handler(msg, guardar_usuario, nombre_completo)


def guardar_usuario(message, nombre_completo):
    chat_id = message.chat.id
    cargo = message.text.strip()
    nombre_apellido = nombre_completo.split(" ", 1)
    nombre = nombre_apellido[0]
    apellido = nombre_apellido[1] if len(nombre_apellido) > 1 else ""

    conn = sqlite3.connect("asamblea_vivo.db")
    cursor = conn.cursor()
    cursor.execute(
        "INSERT OR REPLACE INTO usuarios (chat_id, nombre, apellido, cargo) VALUES (?, ?, ?, ?)",
        (chat_id, nombre, apellido, cargo),
    )
    conn.commit()
    conn.close()

    bot.send_message(
        chat_id,
        f"✅ ¡Registro completado!\n\n"
        f"📋 *Tus datos:*\n• Nombre: {nombre} {apellido}\n• Cargo: {cargo}\n\n"
        f"Usa /asamblea para acceder a la boleta.",
        parse_mode="Markdown",
    )


@bot.message_handler(commands=["asamblea", "menu"])
def abrir_votacion(message):
    chat_id = message.chat.id
    prop = get_propuesta_activa()
    if not prop:
        bot.send_message(
            chat_id,
            "ℹ️ Actualmente no hay ninguna propuesta abierta a votación.",
        )
        return

    prop_id, texto_propuesta = prop
    markup = generar_markup(prop_id)
    mensaje = calcular_conteo(prop_id, texto_propuesta)

    bot.send_message(chat_id, mensaje, reply_markup=markup, parse_mode="Markdown")


# --- BOTONES EN VIVO ---
@bot.callback_query_handler(func=lambda call: call.data.startswith("voto_"))
def procesar_voto(call):
    chat_id = call.message.chat.id
    datos = call.data.split("_")
    prop_id = int(datos[1])
    opcion = datos[2]

    texto_voto = "SI" if opcion == "SI" else ("NO" if opcion == "NO" else "ABSTENCION")

    conn = sqlite3.connect("asamblea_vivo.db")
    cursor = conn.cursor()
    cursor.execute(
        "INSERT OR REPLACE INTO votos (propuesta_id, chat_id, voto) VALUES (?, ?, ?)",
        (prop_id, chat_id, texto_voto),
    )

    # Obtenemos TODOS los participantes que ya han votado esta moción
    cursor.execute("SELECT chat_id FROM votos WHERE propuesta_id = ?", (prop_id,))
    todos_los_votantes = cursor.fetchall()
    conn.commit()
    conn.close()

    prop = get_propuesta_activa()
    if prop and prop[0] == prop_id:
        _, texto_propuesta = prop
        nuevo_mensaje = calcular_conteo(prop_id, texto_propuesta)
        markup = generar_markup(prop_id)

        # Actualiza el mensaje en tiempo real para TODOS los que participaron
        for user_row in todos_los_votantes:
            try:
                bot.edit_message_text(
                    nuevo_mensaje,
                    chat_id=user_row[0],
                    message_id=call.message.message_id,
                    reply_markup=markup,
                    parse_mode="Markdown",
                )
            except Exception:
                pass  # Si alguien borró el chat o bloqueó el bot, continúa sin detenerse

    bot.answer_callback_query(call.id, f"Voto registrado: {opcion}")


# --- COMANDOS ADMIN ---
@bot.message_handler(commands=["propuesta"])
def nueva_propuesta(message):
    if not es_admin(message.from_user.id):
        bot.reply_to(
            message,
            "⛔ Acceso denegado. Solo el administrador puede lanzar propuestas.",
        )
        return

    msg = bot.send_message(
        message.chat.id,
        "✍️ Escribe la propuesta que deseas someter a votación:",
    )
    bot.register_next_step_handler(msg, guardar_propuesta)


def guardar_propuesta(message):
    if message.text.startswith("/"):
        bot.send_message(
            message.chat.id,
            "No se permiten comandos como título.",
        )
        return

    texto_propuesta = message.text.strip()
    conn = sqlite3.connect("asamblea_vivo.db")
    cursor = conn.cursor()
    # Cierra propuestas anteriores
    cursor.execute("UPDATE propuestas SET estado = 'cerrada'")
    cursor.execute(
        "INSERT INTO propuestas (texto, estado) VALUES (?, 'activa')",
        (texto_propuesta,),
    )
    conn.commit()
    conn.close()

    bot.send_message(
        message.chat.id,
        f"🚀 Nueva propuesta publicada:\n_{texto_propuesta}_\n\n"
        f"Todos los usuarios ya pueden verla con /asamblea.",
        parse_mode="Markdown",
    )


if __name__ == "__main__":
    # Inicia el servidor web en segundo plano
    threading.Thread(target=run_web_server, daemon=True).start()
    
    print("🤖 Bot de Asamblea en vivo activo...")
    bot.infinity_polling()
