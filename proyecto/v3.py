import customtkinter as ctk
import cv2
from PIL import Image
import winsound
from ultralytics import YOLO
import serial
import time
import threading
from pathlib import Path
import mysql.connector  # NUEVO: Para conexión a MySQL
from datetime import datetime  # NUEVO: Para timestamps

# Configuración de apariencia global
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

class LoginFrame(ctk.CTkFrame):
    def __init__(self, master, login_callback):
        super().__init__(master)
        self.login_callback = login_callback
        self.grid_rowconfigure((0, 5), weight=1)
        self.grid_columnconfigure((0, 2), weight=1)

        self.lbl_title = ctk.CTkLabel(self, text="ACCESO A LA SEGURIDAD EPP", font=ctk.CTkFont(size=28, weight="bold"))
        self.lbl_title.grid(row=1, column=1, pady=(0, 30))

        self.entry_user = ctk.CTkEntry(self, placeholder_text="Usuario", width=250, height=40)
        self.entry_user.grid(row=2, column=1, pady=10)

        self.entry_password = ctk.CTkEntry(self, placeholder_text="Contraseña", show="*", width=250, height=40)
        self.entry_password.grid(row=3, column=1, pady=10)

        self.lbl_error = ctk.CTkLabel(self, text="", text_color="red")
        self.lbl_error.grid(row=4, column=1)

        self.btn_login = ctk.CTkButton(self, text="Iniciar Sesión", width=250, height=40, command=self.check_login)
        self.btn_login.grid(row=5, column=1, pady=(20, 0))

    def check_login(self):
        user = self.entry_user.get()
        password = self.entry_password.get()
        if user == "admin" and password == "1234":
            self.lbl_error.configure(text="")
            self.entry_password.delete(0, 'end')
            self.login_callback()
        else:
            self.lbl_error.configure(text="Usuario o contraseña incorrectos")

class MainAppFrame(ctk.CTkFrame):
    def __init__(self, master, logout_callback):
        super().__init__(master)
        self.logout_callback = logout_callback

        # --- MODELO YOLO ---
        self.model_path = Path(__file__).resolve().parent.parent / "best.pt"
        try:
            if not self.model_path.exists():
                raise FileNotFoundError(f"No se encontró el modelo en {self.model_path}")
            self.model = YOLO(str(self.model_path))
            self.model_loaded = True
        except Exception as e:
            print(f"Error cargando el modelo: {e}")
            self.model_loaded = False

        # --- ARDUINO ---
        try:
            self.arduino = serial.Serial('COM5', 9600, timeout=1)
            time.sleep(2)
            self.arduino_connected = True
            print("Arduino conectado en COM5")
        except Exception as e:
            self.arduino_connected = False
            print(f"Arduino NO conectado: {e}")

        # NUEVO: Conexión a base de datos MySQL
        self.db_connection = None
        try:
            self.db_connection = mysql.connector.connect(
                host="localhost",
                user="root",
                password="TU_PASSWORD",
                database="bioseguridad_v1"
            )
            print("Conexión a base de datos exitosa")
        except mysql.connector.Error as e:
            print(f"Error conectando a base de datos: {e}")
            self.db_connection = None
        self.estado_arduino = "normal"
        self.alarma_activa = False  
        self.running = False
        self.cap = None
        self.setup_ui()

    def play_alarm_loop(self):
        """Hilo secundario para sonido persistente"""
        while self.alarma_activa:
            winsound.Beep(1000, 400)
            time.sleep(0.1)

    def setup_ui(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.sidebar = ctk.CTkFrame(self, width=200, corner_radius=0)
        self.sidebar.grid(row=0, column=0, sticky="nsew")

        self.logo_label = ctk.CTkLabel(self.sidebar, text="CONTROL DE EPP\nWorkspace", font=ctk.CTkFont(size=20, weight="bold"))
        self.logo_label.grid(row=0, column=0, pady=20, padx=20)

        self.btn_start = ctk.CTkButton(self.sidebar, text="Encender Cámara", command=self.toggle_camera)
        self.btn_start.grid(row=1, column=0, pady=10, padx=20)

        self.btn_stop = ctk.CTkButton(self.sidebar, text="Detener", command=self.stop_camera, state="disabled")
        self.btn_stop.grid(row=2, column=0, pady=10, padx=20)

        self.btn_logout = ctk.CTkButton(self.sidebar, text="Cerrar Sesión", fg_color="#b82121", command=self.logout)
        self.btn_logout.grid(row=3, column=0, pady=40, padx=20)

        self.info_label = ctk.CTkLabel(self.sidebar, text="Estado: Offline", text_color="gray")
        self.info_label.grid(row=5, column=0, pady=20)

        self.video_container = ctk.CTkFrame(self, fg_color="black")
        self.video_container.grid(row=0, column=1, padx=20, pady=20, sticky="nsew")
        self.video_label = ctk.CTkLabel(self.video_container, text="Cámara Apagada")
        self.video_label.pack(expand=True, fill="both")

    # NUEVO: Función para guardar infracciones en la base de datos
    def guardar_infraccion(self, confianza_deteccion, ruta_evidencia=None, planta_area="Planta Principal", id_modelo="YOLOv8"):
        if not self.db_connection:
            print("No hay conexión a base de datos, no se puede guardar infracción")
            return
        
        try:
            cursor = self.db_connection.cursor()
            fecha_hora = datetime.now()
            query = """
                INSERT INTO Infraccion (fecha_hora, planta_area, ruta_evidencia, confianza_deteccion, id_modelo)
                VALUES (%s, %s, %s, %s, %s)
            """
            valores = (fecha_hora, planta_area, ruta_evidencia, confianza_deteccion, id_modelo)
            cursor.execute(query, valores)
            self.db_connection.commit()
            cursor.close()
            print(f"Infracción guardada: {fecha_hora} - Confianza: {confianza_deteccion}")
        except mysql.connector.Error as e:
            print(f"Error guardando infracción: {e}")

    def toggle_camera(self):
        if not self.model_loaded: return
        if not self.running:
            self.cap = cv2.VideoCapture(0)
            if self.cap.isOpened():
                self.running = True
                self.btn_start.configure(state="disabled")
                self.btn_stop.configure(state="normal")
                self.info_label.configure(text="Estado: EN VIVO", text_color="green")
                self.update_frame()

    def update_frame(self):
        if self.running and self.cap.isOpened():
            ret, frame = self.cap.read()
            if ret:
                results = self.model(frame, imgsz=640, conf=0.5, verbose=False)
                frame_out = results[0].plot()

                detecciones = [self.model.names[int(box.cls[0])] for r in results for box in r.boxes]

                # NUEVO: Calcular confianza promedio de detecciones
                confianzas = [box.conf[0] for r in results for box in r.boxes]
                confianza_promedio = sum(confianzas) / len(confianzas) if confianzas else 0

                # --- LÓGICA DE DETECCIÓN ---
                requeridos = ["casco", "guantes", "lentes"]
                falta_epp = any(item not in detecciones for item in requeridos)

                if falta_epp:
                    if self.estado_arduino != "alerta":
                        if self.arduino_connected:
                            self.arduino.write(b'1')  # 🔴 ALERTA
                        self.estado_arduino = "alerta"
                        self.info_label.configure(text="🔴 ALERTA: EPP INCOMPLETO", text_color="red")

                        if not self.alarma_activa:
                            self.alarma_activa = True
                            threading.Thread(target=self.play_alarm_loop, daemon=True).start()
                            # NUEVO: Guardar infracción en base de datos
                            self.guardar_infraccion(confianza_promedio)
                else:
                    if self.estado_arduino != "seguro":
                        if self.arduino_connected:
                            self.arduino.write(b'2')  # 🟢 SEGURO
                        self.estado_arduino = "seguro"
                        self.alarma_activa = False
                        self.info_label.configure(text="🟢 EPP COMPLETO", text_color="green")

                img = cv2.cvtColor(frame_out, cv2.COLOR_BGR2RGB)
                img = Image.fromarray(img)
                imgtk = ctk.CTkImage(light_image=img, dark_image=img, size=(800, 550))
                self.video_label.configure(image=imgtk, text="")
                self.video_label.image = imgtk

            self.after(15, self.update_frame)

    def stop_camera(self):
        self.running = False
        self.alarma_activa = False
        if self.cap:
            self.cap.release()
            self.cap = None
        
        if self.arduino_connected:
            try:
                self.arduino.write(b'0')  # 🔌 APAGADO
                self.estado_arduino = "apagado"
            except:
                pass

        self.video_label.configure(image=None, text="Cámara Apagada")
        self.btn_start.configure(state="normal")
        self.btn_stop.configure(state="disabled")
        self.info_label.configure(text="Estado: Offline", text_color="gray")

    def logout(self):
        self.stop_camera()
        # NUEVO: Cerrar conexión a base de datos
        if self.db_connection:
            self.db_connection.close()
            print("Conexión a base de datos cerrada")
        self.logout_callback()

class Application(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Sistema de Seguridad IA")
        self.geometry("1100x650")
        self.login_frame = LoginFrame(self, self.show_main_app)
        self.main_app_frame = None
        self.login_frame.pack(fill="both", expand=True)

    def show_main_app(self):
        self.login_frame.pack_forget()
        self.main_app_frame = MainAppFrame(self, self.logout)
        self.main_app_frame.pack(fill="both", expand=True)

    def logout(self):
        if self.main_app_frame:
            if self.main_app_frame.arduino_connected:
                self.main_app_frame.arduino.close()
            self.main_app_frame.destroy()
            self.main_app_frame = None
        self.login_frame.pack(fill="both", expand=True)

if __name__ == "__main__":
    app = Application()
    app.mainloop()