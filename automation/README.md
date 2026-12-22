# automation

Scripts de automatización con Playwright.

## Instalación

```bash
cd /home/lucas/Proyectos/librefact
python3 -m venv automation/.venv
automation/.venv/bin/pip install -r automation/requirements.txt
automation/.venv/bin/python -m playwright install chromium
```

## CLI

```bash
# Verificar instalación
automation/.venv/bin/python -m automation doctor

# Iniciar sesión. Si no pasas --ruc/--usuario, los pide por consola;
# la contraseña siempre se pide con getpass (o se lee de SUNAT_CLAVE).
automation/.venv/bin/python -m automation login

# Precargar RUC y usuario, y pedir solo la contraseña
automation/.venv/bin/python -m automation login \
  --ruc 10180103126 \
  --usuario TU_USUARIO_SOL

# Solo abrir la página de login (sin credenciales)
automation/.venv/bin/python -m automation login --dry-run

# Ver el navegador (por defecto corre headless)
automation/.venv/bin/python -m automation login --headed

# Navegador (por defecto firefox; chromium no llega a SUNAT en este equipo)
automation/.venv/bin/python -m automation login --browser firefox

# Ver estado guardado
automation/.venv/bin/python -m automation state

# Primera acción útil: credenciales de API SUNAT
automation/.venv/bin/python -m automation credenciales-api

# Etapa 1: rellenar el registro de usuario secundario (sin guardar)
automation/.venv/bin/python -m automation usuario-secundario

# Crear/actualizar TUTORBOT, marcar los 15 permisos, guardar y verificar
automation/.venv/bin/python -m automation asignar-permisos

# Solo marcar en el navegador, sin guardar en SUNAT
automation/.venv/bin/python -m automation asignar-permisos --dry-run

# Buscar "cert", abrir la solicitud de CDT y aceptar los términos (sin enviar)
automation/.venv/bin/python -m automation certificado

# Aceptar términos, enviar y descargar/guardar el CDT automáticamente
automation/.venv/bin/python -m automation certificado --enviar

# Enviar sin descargar el certificado
automation/.venv/bin/python -m automation certificado --enviar --no-descargar
```

Tras enviar, el script extrae el enlace de descarga de la respuesta de SUNAT,
abre el portal de Reniec, usa `TUTOBOT_PASS` como contraseña del certificado,
descarga el PKCS#12 y lo guarda en el almacén por RUC de la app:

```
secrets/sunat/<RUC>/certificate.p12
secrets/sunat/<RUC>/certificate.pem   # certificado + clave privada
secrets/sunat/<RUC>/credentials.json  # sol_user / sol_password
```

`asignar-permisos` es idempotente: si el usuario ya existe entra por
**Modificar Programas** en vez de crearlo otra vez, no desmarca permisos
existentes y, al final, recarga la lista y reabre los programas para comprobar
que los 15 permisos persistieron. Los checkboxes se localizan por su id HTML y
su rama del árbol (nivel 1–3). Las dos opciones homónimas «Servicio de Envío de
Documentos Electrónicos por Servicio Web» se tratan como permisos distintos.

`usuario-secundario` pasa el mouse por “Bienvenido”, entra a **Administración
de usuarios secundarios**, pulsa **Crear Usuario** y rellena el formulario con
`TUTOBOT_DNI`, `TUTOBOT_EMAIL`, `TUTOBOT_USER` y `TUTOBOT_PASS` de
`automation/.env`. **No pulsa Siguiente ni Guardar**. Para documentos distintos
a DNI también acepta `TUTOBOT_NOMBRES`, `TUTOBOT_APELLIDOS` y
`TUTOBOT_TIPO_DOC` (1 DNI, 4 carné de extranjería, 7 pasaporte).

`credenciales-api` reutiliza la sesión de `login`, busca “api” en el menú,
entra a **Gestión Credenciales de API SUNAT** y:

- si ya existen credenciales, muestra **Nombre, URL, ID y CLAVE**;
- si no existen, registra `SYSTUTOR`, la URL de la aplicación,
  permiso **GRE Emisión de Comprobantes** y alcance **Desktop**.

La URL se resuelve automáticamente en este orden: `--url` >
`SUNAT_APP_URL` / `LIBREFACT_PUBLIC_URL` / `PUBLIC_APP_URL` > servidor local
en ejecución (`VITE_DEV_PORT`, `APP_PORT` y puertos 5173/4173/8086/8098,
verificando que el HTML sea de SYSTUTOR). SUNAT **rechaza localhost e IPs**:
para registrar de verdad hace falta un dominio público.

```bash
# Ver el formulario relleno sin guardar en SUNAT
automation/.venv/bin/python -m automation credenciales-api --dry-run

# Forzar la URL y ver el formulario sin guardar
automation/.venv/bin/python -m automation credenciales-api --dry-run \
  --url https://facturacion.systutor.com
```

También puedes ejecutar el script directo:

```bash
automation/.venv/bin/python automation/iniciar_sesion.py --ruc 10180103126 --usuario TU_USUARIO_SOL
```

## Credenciales

```bash
export SUNAT_RUC=10180103126
export SUNAT_USUARIO=...
read -s SUNAT_CLAVE && export SUNAT_CLAVE
```

Si no defines las variables, el CLI pide RUC, usuario y clave por consola
(la clave con `getpass`, sin mostrarla).

## Seguridad

- No subas `automation/state/` al repositorio: contiene cookies de sesión.
- No pases la clave por argumentos de línea de comandos.
- Si SUNAT muestra captcha o doble factor, el login deberá completarse manualmente.
