#include <iostream>
#include <string>
#include <cstring>
#include <sstream>
#include <thread>
#include <mutex>
#include <map>
#include <set>
#include <vector>
#include <fstream>
#include <filesystem>
#include <sys/socket.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <unistd.h>
#include <netdb.h>
#include <chrono>

#define PROXY_PORT 65436
#define BUFFER_SIZE 8192

namespace fs = std::filesystem;

struct ServerConn {
    std::string tipo;
    std::string ip;
    int puerto;
    int socket_fd;
    bool conectado;
};

std::map<std::string, ServerConn> servidores = {
    {"video", {"video", "", 0, -1, false}},
    {"audio", {"audio", "", 0, -1, false}},
    {"pdf",   {"pdf",   "", 0, -1, false}}
};

std::map<std::string, std::set<std::string>> permisos;
std::map<std::string, std::string> clientes_conectados;

std::mutex mutex_permisos;
std::mutex mutex_servidores;
std::mutex mutex_clientes;

// ------------------- Conectar a servidores -------------------
bool conectar_servidor(const std::string& tipo, const std::string& ip, int puerto) {
    std::lock_guard<std::mutex> lock(mutex_servidores);
    if (servidores[tipo].conectado) {
        close(servidores[tipo].socket_fd);
        servidores[tipo].conectado = false;
    }
    int sock = socket(AF_INET, SOCK_STREAM, 0);
    if (sock < 0) return false;
    struct sockaddr_in addr;
    addr.sin_family = AF_INET;
    addr.sin_port = htons(puerto);
    inet_pton(AF_INET, ip.c_str(), &addr.sin_addr);
    if (connect(sock, (struct sockaddr*)&addr, sizeof(addr)) < 0) {
        close(sock);
        return false;
    }
    servidores[tipo].socket_fd = sock;
    servidores[tipo].ip = ip;
    servidores[tipo].puerto = puerto;
    servidores[tipo].conectado = true;
    std::cout << "[Proxy] Conectado a servidor " << tipo << " en " << ip << ":" << puerto << std::endl;
    return true;
}

// ------------------- Permisos -------------------
bool tiene_permiso(const std::string& cliente_id, const std::string& tipo) {
    std::lock_guard<std::mutex> lock(mutex_permisos);
    auto it = permisos.find(cliente_id);
    if (it == permisos.end()) return false;
    return it->second.find(tipo) != it->second.end();
}

void otorgar_permiso(const std::string& cliente_id, const std::string& tipo) {
    std::lock_guard<std::mutex> lock(mutex_permisos);
    permisos[cliente_id].insert(tipo);
    std::cout << "[Proxy] Permiso otorgado a " << cliente_id << " para " << tipo << std::endl;
}

void revocar_permiso(const std::string& cliente_id, const std::string& tipo) {
    std::lock_guard<std::mutex> lock(mutex_permisos);
    auto it = permisos.find(cliente_id);
    if (it != permisos.end()) {
        it->second.erase(tipo);
        if (it->second.empty()) permisos.erase(it);
        std::cout << "[Proxy] Permiso revocado a " << cliente_id << " para " << tipo << std::endl;
    }
}

// ------------------- Clientes conectados -------------------
void agregar_cliente(const std::string& cliente_id, const std::string& tipo) {
    std::lock_guard<std::mutex> lock(mutex_clientes);
    clientes_conectados[cliente_id] = tipo;
}

void eliminar_cliente(const std::string& cliente_id) {
    std::lock_guard<std::mutex> lock(mutex_clientes);
    clientes_conectados.erase(cliente_id);
}

std::string obtener_lista_clientes() {
    std::lock_guard<std::mutex> lock_clientes(mutex_clientes);
    std::lock_guard<std::mutex> lock_permisos(mutex_permisos);
    std::string respuesta;
    for (const auto& par : clientes_conectados) {
        const std::string& id = par.first;
        const std::string& tipo_cliente = par.second;
        respuesta += id + " (" + tipo_cliente + ") - Permisos: ";
        auto it_perm = permisos.find(id);
        if (it_perm != permisos.end()) {
            for (const auto& tipo : it_perm->second) {
                respuesta += tipo + " ";
            }
        } else {
            respuesta += "ninguno";
        }
        respuesta += "\n";
    }
    if (respuesta.empty()) respuesta = "No hay clientes conectados\n";
    return respuesta;
}

// ------------------- Comunicación con servidores -------------------
std::string enviar_a_servidor(const std::string& tipo, const std::string& cmd) {
    std::lock_guard<std::mutex> lock(mutex_servidores);
    if (!servidores[tipo].conectado) return "ERROR: Servidor no conectado";
    send(servidores[tipo].socket_fd, cmd.c_str(), cmd.size(), 0);
    char buffer[BUFFER_SIZE];
    std::string respuesta;
    while (true) {
        memset(buffer, 0, BUFFER_SIZE);
        int bytes = recv(servidores[tipo].socket_fd, buffer, BUFFER_SIZE - 1, 0);
        if (bytes <= 0) break;
        respuesta += buffer;
        if (respuesta.find('\n') != std::string::npos) break;
    }
    return respuesta;
}

// ------------------- Manejo de descarga (sin PROGRESS intermedios) -------------------
void manejar_descarga(int cliente_fd, const std::string& cliente_id,
                      const std::string& tipo, const std::string& filename) {
    // Validar que filename no esté vacío
    if (filename.empty()) {
        std::string error = "ERROR: Nombre de archivo vacío\n";
        send(cliente_fd, error.c_str(), error.size(), 0);
        std::cout << "[Proxy] Cliente " << cliente_id << " envió comando DOWNLOAD sin nombre" << std::endl;
        return;
    }

    // Verificar permiso
    if (!tiene_permiso(cliente_id, tipo)) {
        std::string error = "ERROR: Permiso denegado para " + tipo + "\n";
        send(cliente_fd, error.c_str(), error.size(), 0);
        std::cout << "[Proxy] Cliente final " << cliente_id << " intentó descargar de " << tipo << " sin permiso" << std::endl;
        return;
    }

    std::lock_guard<std::mutex> lock(mutex_servidores);
    if (!servidores[tipo].conectado) {
        send(cliente_fd, "ERROR: Servidor no conectado\n", 29, 0);
        return;
    }

    // Enviar comando DOWNLOAD al servidor
    std::string cmd = "DOWNLOAD " + filename + "\n";
    send(servidores[tipo].socket_fd, cmd.c_str(), cmd.size(), 0);

    // Recibir respuesta del servidor (primero debe venir SIZE)
    char buffer[BUFFER_SIZE];
    memset(buffer, 0, BUFFER_SIZE);
    int bytes = recv(servidores[tipo].socket_fd, buffer, BUFFER_SIZE - 1, 0);
    if (bytes <= 0) {
        send(cliente_fd, "ERROR: Servidor no responde\n", 28, 0);
        return;
    }
    
    std::string respuesta(buffer);
    // Si el servidor devuelve un error (por ej. archivo no encontrado)
    if (respuesta.rfind("ERROR", 0) == 0) {
        send(cliente_fd, buffer, bytes, 0);
        std::cout << "[Proxy] Servidor devolvió error para " << filename << ": " << respuesta;
        return;
    }

    // Debe ser SIZE
    if (respuesta.rfind("SIZE ", 0) != 0) {
        send(cliente_fd, "ERROR: Respuesta inesperada del servidor\n", 40, 0);
        return;
    }

    // Reenviar SIZE al cliente
    send(cliente_fd, buffer, bytes, 0);
    
    // Extraer el tamaño
    size_t total_size = std::stoull(respuesta.substr(5));
    std::cout << "[Proxy] Descargando " << filename << " (" << total_size << " bytes) para " << cliente_id << std::endl;

    // Recibir y reenviar el archivo en bloques SIN enviar PROGRESS (solo al final)
    size_t recibidos = 0;
    auto start_time = std::chrono::steady_clock::now();
    
    while (recibidos < total_size) {
        memset(buffer, 0, BUFFER_SIZE);
        int chunk = recv(servidores[tipo].socket_fd, buffer, BUFFER_SIZE, 0);
        if (chunk <= 0) break;
        
        // Reenviar datos al cliente
        send(cliente_fd, buffer, chunk, 0);
        recibidos += chunk;
    }

    auto end_time = std::chrono::steady_clock::now();
    auto elapsed = std::chrono::duration_cast<std::chrono::milliseconds>(end_time - start_time).count();

    if (recibidos == total_size) {
        send(cliente_fd, "DOWNLOAD_COMPLETE\n", 19, 0);
        std::cout << "[Proxy] ✅ Descarga completada: " << filename 
                  << " (" << total_size << " bytes en " << elapsed << " ms) para " << cliente_id << std::endl;
    } else {
        send(cliente_fd, "ERROR: Descarga incompleta\n", 27, 0);
        std::cout << "[Proxy] ❌ ERROR: Descarga incompleta de " << filename 
                  << " (" << recibidos << "/" << total_size << " bytes)" << std::endl;
    }
}

// ------------------- Atender cliente -------------------
void atender_cliente(int cliente_fd) {
    struct sockaddr_in addr;
    socklen_t addr_len = sizeof(addr);
    getpeername(cliente_fd, (struct sockaddr*)&addr, &addr_len);
    std::string cliente_ip = inet_ntoa(addr.sin_addr);
    int cliente_puerto = ntohs(addr.sin_port);
    std::string cliente_id = "cliente-" + cliente_ip + "-" + std::to_string(cliente_puerto);

    bool tipo_determinado = false;
    bool es_proxy = false;

    char buffer[BUFFER_SIZE];
    while (true) {
        memset(buffer, 0, BUFFER_SIZE);
        int bytes = recv(cliente_fd, buffer, BUFFER_SIZE - 1, 0);
        if (bytes <= 0) {
            std::cout << "[Proxy] Cliente " << cliente_id << " desconectado" << std::endl;
            eliminar_cliente(cliente_id);
            break;
        }
        std::string cmd(buffer);
        std::istringstream iss(cmd);
        std::string comando;
        iss >> comando;

        if (!tipo_determinado) {
            if (comando.rfind("ADMIN_", 0) == 0) {
                es_proxy = true;
                agregar_cliente(cliente_id, "proxy");
                std::cout << "[Proxy] Cliente proxy conectado: " << cliente_id << std::endl;
            } else {
                es_proxy = false;
                agregar_cliente(cliente_id, "final");
                std::cout << "[Proxy] Cliente final conectado: " << cliente_id << std::endl;
            }
            tipo_determinado = true;
        }

        if (comando == "ADMIN_GRANT") {
            if (!es_proxy) { send(cliente_fd, "ERROR: Solo proxy puede administrar\n", 35, 0); continue; }
            std::string id, tipo;
            iss >> id >> tipo;
            otorgar_permiso(id, tipo);
            send(cliente_fd, "OK Permiso otorgado\n", 20, 0);
        }
        else if (comando == "ADMIN_REVOKE") {
            if (!es_proxy) { send(cliente_fd, "ERROR: Solo proxy puede administrar\n", 35, 0); continue; }
            std::string id, tipo;
            iss >> id >> tipo;
            revocar_permiso(id, tipo);
            send(cliente_fd, "OK Permiso revocado\n", 20, 0);
        }
        else if (comando == "ADMIN_LIST_CLIENTS") {
            if (!es_proxy) { send(cliente_fd, "ERROR: Solo proxy puede administrar\n", 35, 0); continue; }
            std::string lista = obtener_lista_clientes();
            send(cliente_fd, lista.c_str(), lista.size(), 0);
        }
        else if (comando == "LIST") {
            if (es_proxy) { send(cliente_fd, "ERROR: Comando no permitido para proxy\n", 38, 0); continue; }
            std::string tipo;
            iss >> tipo;
            std::string lista = enviar_a_servidor(tipo, "LIST\n");
            send(cliente_fd, lista.c_str(), lista.size(), 0);
        }
        else if (comando == "DOWNLOAD") {
            if (es_proxy) { send(cliente_fd, "ERROR: Comando no permitido para proxy\n", 38, 0); continue; }
            std::string tipo, filename;
            iss >> tipo >> filename;
            manejar_descarga(cliente_fd, cliente_id, tipo, filename);
        }
        else {
            send(cliente_fd, "ERROR: Comando desconocido\n", 27, 0);
        }
    }
    close(cliente_fd);
}

// ------------------- Main -------------------
int main(int argc, char* argv[]) {
    if (argc >= 4) {
        for (int i = 1; i < argc; i += 3) {
            if (i + 2 < argc) {
                std::string tipo = argv[i];
                std::string ip = argv[i+1];
                int puerto = std::stoi(argv[i+2]);
                conectar_servidor(tipo, ip, puerto);
            }
        }
    } else {
        std::cout << "[Proxy] No se especificaron servidores. Usa: " << argv[0]
                  << " video IP PUERTO audio IP PUERTO pdf IP PUERTO" << std::endl;
    }

    int server_fd, client_fd;
    struct sockaddr_in address;
    int opt = 1;
    socklen_t addrlen = sizeof(address);

    server_fd = socket(AF_INET, SOCK_STREAM, 0);
    setsockopt(server_fd, SOL_SOCKET, SO_REUSEADDR | SO_REUSEPORT, &opt, sizeof(opt));

    address.sin_family = AF_INET;
    address.sin_addr.s_addr = INADDR_ANY;
    address.sin_port = htons(PROXY_PORT);

    bind(server_fd, (struct sockaddr*)&address, sizeof(address));
    listen(server_fd, 10);

    std::cout << "╔════════════════════════════════════════════════════════╗" << std::endl;
    std::cout << "║     Proxy Orquestador - Sistema Multimedia            ║" << std::endl;
    std::cout << "║     Escuchando en puerto " << PROXY_PORT << "                         ║" << std::endl;
    std::cout << "╚════════════════════════════════════════════════════════╝" << std::endl;

    while (true) {
        client_fd = accept(server_fd, (struct sockaddr*)&address, &addrlen);
        std::thread(atender_cliente, client_fd).detach();
    }
    close(server_fd);
    return 0;
}