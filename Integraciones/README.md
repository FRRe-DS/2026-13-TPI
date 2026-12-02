# Integraciones con otros módulos - M5

## 1. Requisitos previos

- Docker Desktop instalado y ejecutándose.
- Git instalado.
- Keycloak (M1) configurado y funcionando.
- Repositorio de M5 actualizado.

## 2. Configuración del entorno

Desde la raíz del repositorio, crear el archivo .env
a partir de la plantilla .env.example:

```powershell
Copy-Item .env.example .env
```

Si ya existe un archivo .env, conservarlo y completar
únicamente las variables faltantes.

### Credenciales necesarias

| Variable | Descripción |
|---|---|
| M2_CLAVE_TOKENS | Clave de desarrollo compatible con M2. |
| M2_POSTGRES_PASSWORD | Contraseña de la base de datos de M2. |
| M6_CLIENT_SECRET | Credencial del cliente M6 en Keycloak. |
| M9_CLIENT_SECRET | Credencial del cliente M9 en Keycloak. |
| RABBITMQ_PASSWORD_M8 | Contraseña de RabbitMQ utilizada por M8. |

Solicitar al equipo las credenciales del entorno de
integración y colocarlas en el archivo .env local.

No publicar credenciales privadas en GitHub.

## 3. Módulos disponibles

| Módulo | Puerto | Archivo |
|---|---|---|
| M2 | 8082 | compose.m2.yaml |
| M3 | 3003 | compose.m3.yaml |
| M4 | 4004 | compose.m4.yaml |
| M6 | 3006 | compose.m6.yaml |
| M7 | 8007 | compose.m7.yaml |
| M8 | 8088 | compose.m8.yaml |
| M9 | 3009 | compose.m9.yaml |

## 4. Levantar los módulos

Ejecutar los siguientes comandos desde la raíz
del repositorio de M5.

### M2

```powershell
docker compose --env-file .env -p m2 -f Integraciones/compose.m2.yaml up -d
```

### M3

```powershell
docker compose --env-file .env -p m3 -f Integraciones/compose.m3.yaml up -d
```

### M4

```powershell
docker compose --env-file .env -p m4 -f Integraciones/compose.m4.yaml up -d
```

### M6

```powershell
docker compose --env-file .env -p m6 -f Integraciones/compose.m6.yaml up -d
```

### M7

```powershell
docker compose --env-file .env -p m7 -f Integraciones/compose.m7.yaml up -d
```

### M8

```powershell
docker compose --env-file .env -p m8 -f Integraciones/compose.m8.yaml up -d
```

### M9

```powershell
docker compose --env-file .env -p m9 -f Integraciones/compose.m9.yaml up -d
```

## 5. Verificar los contenedores

```powershell
docker ps
```

Para consultar los logs de un módulo, por ejemplo M8:

```powershell
docker logs m8_api --tail 100
```

## 6. Detener un módulo

Por ejemplo, para detener M8:

```powershell
docker compose --env-file .env -p m8 -f Integraciones/compose.m8.yaml stop
```

## 7. Consideraciones

- Las URL de .env.example están configuradas para
  ejecutar M5 localmente y los módulos externos en Docker.
- Cada módulo utiliza su propio proyecto de Docker Compose.
- Verificar que los puertos requeridos estén disponibles.
- Si ya existen contenedores de estos módulos, reutilizar
  sus nombres de proyecto originales para evitar conflictos.
- Las credenciales deben coincidir con las configuradas
  en los servicios correspondientes.
- No subir el archivo .env al repositorio.