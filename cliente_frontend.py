import socket
import threading
import tkinter as tk
from tkinter import ttk, messagebox
import os

PROXY_HOST = "127.0.0.1"
PROXY_PORT = 65436

class ClienteMultimedia:
    def __init__(self, root):
        self.root = root
        self.root.title("Cliente Multimedia - Proxy")
        self.root.geometry("700x500")

        self.socket = None
        self.receive_thread = None
        self.downloading = False
        self.buffer = ""          # Buffer para mensajes de texto (no binarios)
        self.download_buffer = b""  # Buffer para datos binarios durante descarga
        self.total_size = 0
        self.downloaded_bytes = 0
        self.download_file_handle = None
        self.download_filename = ""
        self.last_progress = -1

        self.active_server = tk.StringVar(value="video")
        self.progress_var = tk.IntVar()

        self.create_widgets()
        self.connect_to_proxy()
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)

    def create_widgets(self):
        # Selección de servidor (tipo)
        active_frame = tk.LabelFrame(self.root, text="Seleccionar servidor")
        active_frame.pack(fill="x", padx=10, pady=5)
        for tipo in ["video", "audio", "pdf"]:
            tk.Radiobutton(active_frame, text=tipo.upper(), variable=self.active_server,
                           value=tipo, command=self.refresh_list).pack(side="left", padx=10)

        # Lista de archivos
        list_frame = tk.Frame(self.root)
        list_frame.pack(fill="both", expand=True, padx=10, pady=5)
        tk.Label(list_frame, text="Archivos disponibles:").pack(anchor="w")
        self.file_listbox = tk.Listbox(list_frame, height=12)
        self.file_listbox.pack(side="left", fill="both", expand=True)
        scrollbar = tk.Scrollbar(list_frame, orient="vertical", command=self.file_listbox.yview)
        scrollbar.pack(side="right", fill="y")
        self.file_listbox.config(yscrollcommand=scrollbar.set)

        btn_refresh = tk.Button(self.root, text="Refrescar lista", command=self.refresh_list)
        btn_refresh.pack(pady=5)

        # Descarga
        download_frame = tk.Frame(self.root)
        download_frame.pack(fill="x", padx=10, pady=5)
        tk.Label(download_frame, text="Nombre del archivo:").pack(side="left")
        self.filename_entry = tk.Entry(download_frame, width=30)
        self.filename_entry.pack(side="left", padx=5)
        self.download_btn = tk.Button(download_frame, text="Descargar", command=self.download_file)
        self.download_btn.pack(side="left", padx=5)

        self.progress_bar = ttk.Progressbar(self.root, variable=self.progress_var, maximum=100)
        self.progress_bar.pack(fill="x", padx=10, pady=5)
        self.progress_label = tk.Label(self.root, text="")
        self.progress_label.pack()

        self.status_label = tk.Label(self.root, text="Conectando...", fg="gray")
        self.status_label.pack(side="bottom", pady=5)

    def connect_to_proxy(self):
        try:
            self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.socket.connect((PROXY_HOST, PROXY_PORT))
            self.receive_thread = threading.Thread(target=self.receive_messages, daemon=True)
            self.receive_thread.start()
            self.status_label.config(text="Conectado al proxy", fg="green")
        except Exception as e:
            self.status_label.config(text=f"Error: {e}", fg="red")
            messagebox.showerror("Error", f"No se pudo conectar al proxy:\n{e}")

    def receive_messages(self):
        while True:
            try:
                data = self.socket.recv(4096)
                if not data:
                    break

                if self.downloading:
                    # Estamos en modo descarga: acumulamos los datos
                    self.download_buffer += data
                    self.downloaded_bytes += len(data)
                    # Escribir al archivo todo lo que podamos, pero sin pasarnos
                    # Solo escribimos hasta el tamaño total
                    write_size = min(len(self.download_buffer), self.total_size - (self.downloaded_bytes - len(data)))
                    if write_size > 0:
                        self.download_file_handle.write(self.download_buffer[:write_size])
                        self.download_buffer = self.download_buffer[write_size:]
                    
                    # Si ya recibimos todo el archivo
                    if self.downloaded_bytes >= self.total_size:
                        # Cerrar archivo
                        self.download_file_handle.close()
                        self.download_file_handle = None
                        self.downloading = False
                        self.download_btn.config(state="normal")
                        self.progress_var.set(100)
                        self.progress_label.config(text="¡Descarga completada!")
                        messagebox.showinfo("Éxito", f"Archivo descargado en descargas/{self.download_filename}")
                        print(f"[Cliente] Descarga completada: {self.download_filename}")

                        # Procesar el resto del buffer (podría contener DOWNLOAD_COMPLETE u otros mensajes)
                        if self.download_buffer:
                            # Decodificar el buffer restante como texto y procesarlo
                            rest_text = self.download_buffer.decode('utf-8', errors='ignore')
                            self.download_buffer = b""
                            # Dividir en líneas y procesar
                            self.buffer += rest_text
                            while "\n" in self.buffer:
                                line, self.buffer = self.buffer.split("\n", 1)
                                self.process_message(line)
                    else:
                        # Actualizar progreso cada 2%
                        progress = int((self.downloaded_bytes * 100) / self.total_size)
                        if progress != self.last_progress and progress % 2 == 0:
                            self.last_progress = progress
                            self.root.after(0, self.update_progress, progress)
                else:
                    # Modo normal: decodificar como texto y procesar líneas
                    text = data.decode('utf-8', errors='ignore')
                    self.buffer += text
                    while "\n" in self.buffer:
                        line, self.buffer = self.buffer.split("\n", 1)
                        self.process_message(line)
            except Exception as e:
                print(f"Error en receive: {e}")
                break

    def update_progress(self, value):
        self.progress_var.set(value)
        self.progress_label.config(text=f"Descargando... {value}%")

    def process_message(self, msg):
        msg = msg.strip()
        if not msg:
            return

        # Si estamos descargando, los mensajes de texto deberían ser manejados aquí
        # (aunque durante la descarga no se esperan mensajes de texto)
        if msg.startswith("SIZE "):
            # Iniciar descarga
            size = int(msg.split()[1])
            self.total_size = size
            self.downloaded_bytes = 0
            self.last_progress = -1
            self.downloading = True
            self.download_btn.config(state="disabled")
            self.progress_var.set(0)
            self.progress_label.config(text=f"Iniciando descarga ({size} bytes)...")
            
            # Crear carpeta descargas y archivo
            os.makedirs("descargas", exist_ok=True)
            self.download_filename = self.filename_entry.get().strip()
            if not self.download_filename:
                self.download_filename = "archivo_descargado"
            filepath = os.path.join("descargas", self.download_filename)
            self.download_file_handle = open(filepath, "wb")
            # Limpiar buffers
            self.download_buffer = b""
            print(f"[Cliente] Descargando {self.download_filename} ({size} bytes)")

        elif msg.startswith("DOWNLOAD_COMPLETE"):
            # Ya se maneja en la lógica de descarga, pero por si acaso
            if self.download_file_handle:
                self.download_file_handle.close()
                self.download_file_handle = None
            self.downloading = False
            self.download_btn.config(state="normal")
            self.progress_label.config(text="¡Descarga completada!")
            self.progress_var.set(100)
            messagebox.showinfo("Éxito", f"Archivo descargado en descargas/{self.download_filename}")
            print(f"[Cliente] Descarga completada: {self.download_filename}")

        elif msg.startswith("ERROR"):
            self.progress_label.config(text="Error")
            self.downloading = False
            self.download_btn.config(state="normal")
            if self.download_file_handle:
                self.download_file_handle.close()
                self.download_file_handle = None
            messagebox.showerror("Error", msg)

        else:
            # Lista de archivos (cuando no estamos descargando)
            if not self.downloading:
                self.file_listbox.delete(0, tk.END)
                for f in msg.splitlines():
                    if f.strip():
                        self.file_listbox.insert(tk.END, f)

    def send_command(self, cmd):
        try:
            self.socket.sendall((cmd + "\n").encode())
        except Exception as e:
            messagebox.showerror("Error", f"Perdida conexión con proxy: {e}")

    def refresh_list(self):
        tipo = self.active_server.get()
        self.send_command(f"LIST {tipo}")

    def download_file(self):
        if self.downloading:
            return
        tipo = self.active_server.get()
        filename = self.filename_entry.get().strip()
        if not filename:
            selection = self.file_listbox.curselection()
            if selection:
                filename = self.file_listbox.get(selection[0])
            else:
                messagebox.showwarning("Aviso", "Seleccione o escriba un nombre de archivo")
                return
        self.filename_entry.delete(0, tk.END)
        self.filename_entry.insert(0, filename)
        self.send_command(f"DOWNLOAD {tipo} {filename}")

    def on_closing(self):
        if self.socket:
            self.socket.close()
        self.root.destroy()

if __name__ == "__main__":
    root = tk.Tk()
    app = ClienteMultimedia(root)
    root.mainloop()