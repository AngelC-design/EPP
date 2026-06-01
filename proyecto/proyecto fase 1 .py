import customtkinter as ctk
import cv2
from PIL import Image
from ultralytics import YOLO
import serial
import time

# Configuración de apariencia global
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

class LoginFrame(ctk.CTkFrame):
    def __init__(self, master, login_callback):
        super().__init__(master)
        self.login_callback = login_callback
        self.grid_rowconfigure((0, 5), weight=1)
        self.grid_columnconfigure((0, 2), weight=1)

        self.lbl_title = ctk.CTkLabel(self, text="IA CONTROL", font=ctk.CTkFont(size=28, weight="bold"))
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
        self.model_path = r"C:\Users\angel\Desktop\proyecto Integrador\best.pt"
        try:
            self.model = YOLO(self.model_path)
            self.model_loaded = True
            print(f"Modelo cargado correctamente. Clases: {self.model.names}")
        except Exception as e:
            print(f"Error cargando el modelo: {e}")
            self.model_loaded = False

        # --- ARDUINO ---
        try:
            self.arduino = serial.Serial('COM5', 9600, timeout=1)
            time.sleep(2) # Espera de seguridad para sincronización
            self.arduino_connected = True
            print("Arduino conectado en COM5")
        except Exception as e:
            self.arduino_connected = False
            print(f"Arduino NO conectado: {e}")

        self.estado_arduino = "normal"
        self.running = False
        self.cap = None
        self.setup_ui()

    def setup_ui(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # Sidebar
        self.sidebar = ctk.CTkFrame(self, width=200, corner_radius=0)
        self.sidebar.grid(row=0, column=0, sticky="nsew")

        self.logo_label = ctk.CTkLabel(self.sidebar, text="IA CONTROL\nWorkspace", font=ctk.CTkFont(size=20, weight="bold"))
        self.logo_label.grid(row=0, column=0, pady=20, padx=20)

        self.btn_start = ctk.CTkButton(self.sidebar, text="Encender Cámara", command=self.toggle_camera)
        self.btn_start.grid(row=1, column=0, pady=10, padx=20)

        self.btn_stop = ctk.CTkButton(self.sidebar, text="Detener", command=self.stop_camera, state="disabled")
        self.btn_stop.grid(row=2, column=0, pady=10, padx=20)

        self.btn_logout = ctk.CTkButton(self.sidebar, text="Cerrar Sesión", fg_color="#b82121", command=self.logout)
        self.btn_logout.grid(row=3, column=0, pady=40, padx=20)

        self.info_label = ctk.CTkLabel(self.sidebar, text="Estado: Offline", text_color="gray")
        self.info_label.grid(row=5, column=0, pady=20)

        # Video
        self.video_container = ctk.CTkFrame(self, fg_color="black")
        self.video_container.grid(row=0, column=1, padx=20, pady=20, sticky="nsew")
        self.video_label = ctk.CTkLabel(self.video_container, text="Cámara Apagada")
        self.video_label.pack(expand=True, fill="both")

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

                # --- LÓGICA DE ARDUINO MEJORADA ---
                if self.arduino_connected:
                    # Si falta ALGO de los tres:
                    if ("casco" not in detecciones or 
                        "guantes" not in detecciones or 
                        "lentes" not in detecciones):

                        if self.estado_arduino != "alerta":
                            self.arduino.write(b'1') # Envía señal de Rojo
                            self.estado_arduino = "alerta"
                            self.info_label.configure(text="🔴 ALERTA: EPP INCOMPLETO", text_color="red")
                            print("🔴 ALERTA → ACTIVANDO LED ROJO")
                    else:
                        # Si están los TRES presentes:
                        if self.estado_arduino != "normal":
                            self.arduino.write(b'0') # Envía señal de Verde
                            self.estado_arduino = "normal"
                            self.info_label.configure(text="🟢 EPP COMPLETO", text_color="green")
                            print("🟢 SEGURO → ACTIVANDO LED VERDE")

                # Mostrar imagen
                img = cv2.cvtColor(frame_out, cv2.COLOR_BGR2RGB)
                img = Image.fromarray(img)
                imgtk = ctk.CTkImage(light_image=img, dark_image=img, size=(800, 550))
                self.video_label.configure(image=imgtk, text="")
                self.video_label.image = imgtk

            self.after(15, self.update_frame)
    def stop_camera(self):
        self.running = False
        if self.cap: self.cap.release()
        if self.arduino_connected:
            self.arduino.write(b'0')
            self.estado_arduino = "normal"
        self.video_label.configure(image=None, text="Cámara Apagada")
        self.btn_start.configure(state="normal")
        self.btn_stop.configure(state="disabled")
        self.info_label.configure(text="Estado: Offline", text_color="gray")

    def logout(self):
        self.stop_camera()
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