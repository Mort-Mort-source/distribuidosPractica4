# Instructivo de Uso

## Paso: 1

los clientes en otra pc 
deberan cambiar la variable "PROXY_HOST", en el archivo **"proxy_frontend,py"** con el valor de la IP de la pc donde encuenta el servidor
```python
PROXY_HOST = "192.168.100.178"
PROXY_PORT = 65436
```
## Paso: 2 
los clientes en otra pc 
deberan cambiar la variable "PROXY_HOST", en el archivo **"cliente_frontend,py"** con el valor de la IP de la pc donde encuenta el servidor
```python
PROXY_HOST = "192.168.100.178"
PROXY_PORT = 65436
```
## Paso: 3 (Levantar servidor)
**(Nota: todos los siguientes pasos se ejecutan en la raiz del archivo)**

en una terminal compilar el servidor con 
```bash
g++ -std=c++17 -pthread servidor_multimedia.cpp -o servidor
```
En 3 terminales separadas ejecutar 
```bash
./servidor 65433 videos/
./servidor 65434 audios/
./servidor 65435 pdfs/
```
## Paso: 4 (Levantar proxy)
en una terminal compila el proxy
```bash
g++ -std=c++17 -pthread proxy_backend.cpp -o proxy_backend
```
en otra terminal levanta el frontend del proxy 
```bash
python3 proxy_frontend.py
```
## Paso: 5 (Levantar cliente final)

en una terminal ejecuta
```bash
python3 cliente_frontend.py
```