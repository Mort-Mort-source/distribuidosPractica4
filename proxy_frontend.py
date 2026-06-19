import socket
import threading
import tkinter as tk
from tkinter import ttk, messagebox
import os

PROXY_HOST = "127.0.0.1"
PROXY_PORT = 65436

class ProxyAdmin:
    def __init__(self, root):
        self.root = root
        self.root.title("Proxy - Administrador de permisos")
        self.root.geometry("750x550")

        self.socket = None
        self.receive_thread = None
        self.clientes = {}
        self.buffer = ""
        self.lock = threading.Lock()

        self.create_widgets()
        self.connect_to_proxy()
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)

    def create_widgets(self):
        top_frame = tk.Frame(self.root)
        top_frame.pack(fill="x", padx=10, pady=5)
        self.status_label = tk.Label(top_frame, text="Conectando al proxy...", fg="gray")
        self.status_label.pack(side="left")
        tk.Button(top_frame, text="Refrescar clientes", command=self.refresh_clients).pack(side="right")

        list_frame = tk.LabelFrame(self.root, text="Clientes conectados")
        list_frame.pack(fill="both", expand=True, padx=10, pady=5)
        self.client_listbox = tk.Listbox(list_frame, height=12)
        self.client_listbox.pack(side="left", fill="both", expand=True)
        scrollbar = tk.Scrollbar(list_frame, orient="vertical", command=self.client_listbox.yview)
        scrollbar.pack(side="right", fill="y")
        self.client_listbox.config(yscrollcommand=scrollbar.set)
        self.client_listbox.bind('<<ListboxSelect>>', self.on_client_select)

        perm_frame = tk.LabelFrame(self.root, text="Gestionar permisos (selecciona un cliente)")
        perm_frame.pack(fill="x", padx=10, pady=5)

        self.perm_buttons = {}
        for tipo in ["video", "audio", "pdf"]:
            btn = tk.Button(perm_frame, text=tipo.upper(), width=10,
                            command=lambda t=tipo: self.toggle_permiso(t))
            btn.pack(side="left", padx=5, pady=5)
            self.perm_buttons[tipo] = btn

        self.selected_label = tk.Label(perm_frame, text="Ningún cliente seleccionado")
        self.selected_label.pack(side="left", padx=10)

    def connect_to_proxy(self):
        try:
            self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.socket.connect((PROXY_HOST, PROXY_PORT))
            self.receive_thread = threading.Thread(target=self.receive_messages, daemon=True)
            self.receive_thread.start()
            self.status_label.config(text="Conectado al proxy", fg="green")
            self.refresh_clients()
        except Exception as e:
            self.status_label.config(text=f"Error: {e}", fg="red")
            messagebox.showerror("Error", f"No se pudo conectar al proxy:\n{e}")

    def receive_messages(self):
        while True:
            try:
                data = self.socket.recv(4096).decode()
                if not data:
                    break
                with self.lock:
                    self.buffer += data
                    while "\n" in self.buffer:
                        line, self.buffer = self.buffer.split("\n", 1)
                        self.process_message(line)
            except Exception as e:
                print(f"Error en receive: {e}")
                break

    def process_message(self, msg):
        msg = msg.strip()
        if not msg:
            return

        if msg.startswith("OK"):
            self.status_label.config(text=msg, fg="blue")
            if "Permiso" in msg:
                self.root.after(500, self.refresh_clients)
            return

        if msg.startswith("ERROR"):
            self.status_label.config(text=msg, fg="red")
            if "Comando" not in msg and "permiso" not in msg:
                messagebox.showerror("Error", msg)
            return

        if "cliente-" in msg or "No hay clientes" in msg:
            self.client_listbox.insert(tk.END, msg)
            self.parse_client_line(msg)
            return

        print(f"Mensaje no procesado: {msg}")

    def parse_client_line(self, line):
        try:
            parts = line.split(" - ")
            if len(parts) != 2:
                return
            id_part = parts[0]
            permisos_part = parts[1].replace("Permisos: ", "")
            id_limpio = id_part.split(" (")[0]
            tipo = id_part.split("(")[1].split(")")[0] if "(" in id_part else "desconocido"
            permisos = set(permisos_part.split()) if permisos_part != "ninguno" else set()
            self.clientes[id_limpio] = {"tipo": tipo, "permisos": permisos}
        except:
            pass

    def send_command(self, cmd):
        try:
            self.socket.sendall((cmd + "\n").encode())
        except Exception as e:
            messagebox.showerror("Error", f"Perdida conexión con proxy: {e}")

    def refresh_clients(self):
        self.client_listbox.delete(0, tk.END)
        self.clientes.clear()
        self.send_command("ADMIN_LIST_CLIENTS")

    def on_client_select(self, event):
        selection = self.client_listbox.curselection()
        if not selection:
            self.selected_label.config(text="Ningún cliente seleccionado")
            self.clear_perm_buttons()
            return
        index = selection[0]
        item_text = self.client_listbox.get(index)
        cliente_id = item_text.split(" ")[0]
        if cliente_id in self.clientes:
            self.selected_label.config(text=f"Cliente: {cliente_id}")
            permisos = self.clientes[cliente_id]["permisos"]
            self.update_perm_buttons(permisos)
        else:
            self.selected_label.config(text="Cliente no encontrado")
            self.clear_perm_buttons()

    def update_perm_buttons(self, permisos):
        for tipo, btn in self.perm_buttons.items():
            if tipo in permisos:
                btn.config(text=f"{tipo.upper()} ✔", bg="lightgreen")
            else:
                btn.config(text=tipo.upper(), bg="lightgray")

    def clear_perm_buttons(self):
        for btn in self.perm_buttons.values():
            btn.config(text=btn.cget("text").split(" ")[0].upper(), bg="lightgray")

    def toggle_permiso(self, tipo):
        selection = self.client_listbox.curselection()
        if not selection:
            messagebox.showwarning("Aviso", "Seleccione un cliente primero")
            return
        index = selection[0]
        item_text = self.client_listbox.get(index)
        cliente_id = item_text.split(" ")[0]
        if cliente_id not in self.clientes:
            messagebox.showerror("Error", "Cliente no encontrado")
            return

        permisos_actuales = self.clientes[cliente_id]["permisos"]
        if tipo in permisos_actuales:
            self.send_command(f"ADMIN_REVOKE {cliente_id} {tipo}")
        else:
            self.send_command(f"ADMIN_GRANT {cliente_id} {tipo}")

    def on_closing(self):
        if self.socket:
            self.socket.close()
        self.root.destroy()

if __name__ == "__main__":
    root = tk.Tk()
    app = ProxyAdmin(root)
    root.mainloop()