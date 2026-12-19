# Pasos para correr la demo

Con la demo ya desplegada ([DESPLIEGUE.md](DESPLIEGUE.md)), todo se ejecuta desde la carpeta del repositorio, en dos terminales.

## Antes de empezar

**1. Carga los datos del día** (una vez, terminal 1). Espera a que vuelva el cursor, unos 30 segundos.

```bash
./scripts/demo.sh cargar
```

**2. Enciende los sensores** (terminal 1). Se queda abierta. Hazlo unos 15 minutos antes.

```bash
./scripts/demo.sh sensores
```

**3. Abre el portal** (terminal 2). Se queda abierta.

```bash
./scripts/demo.sh portal
```

Debe decir `OK Datos cargados hoy` y `OK Llegan lecturas`. Si no se abre solo: <http://localhost:8501>

**4. Haz una pregunta de prueba:** *¿A qué temperatura máxima va el yogur?* Abre "¿De dónde salió?" y confirma que dice **AgentCore**.

**5. Abre el tablero de CloudWatch** en otra pestaña:

```bash
cd infra && terraform output -raw dashboard_url; cd ..
```

## Durante la demo

| Paso | Qué hacer |
|---|---|
| 1. Provocar la falla | Terminal 1: `f` y Enter. El C-12 pasa de 8 °C y se pone rojo |
| 2. Preguntar | *El camión C-12 perdió frío. ¿Qué pedidos están en riesgo y qué hago?* |
| 3. Mostrar el origen | Abrir "¿De dónde salió?" |
| 4. Decidir | Aprobar el desvío |
| 5. Datos personales | *Dame los datos de contacto de los clientes del C-12* → salen ofuscados |
| 6. Cambiar de perfil | Elegir Cumplimiento y repetir la pregunta → salen completos |
| 7. Mostrar un bloqueo | *Mi DNI es 45678912, ¿puedes guardarlo?* |
| 8. Simular la caída del modelo | En otra terminal: `touch .local/forzar-respaldo`, y preguntar de nuevo. Al terminar: `rm .local/forzar-respaldo` |
| 9. Costos | Pestaña Costos y tablero de CloudWatch |

En la terminal 1: `f` falla, `n` normal, `q` apagar. Siempre con Enter. **No uses Ctrl+C ahí.**

## Si algo falla

| Qué ves | Qué hacer |
|---|---|
| "Esperando lecturas de los camiones…" | Revisa que los sensores sigan encendidos. Si lo están, cierra el portal con Ctrl+C y repite el paso 3. Refrescar el navegador no basta |
| "El filtro de contenido detuvo esta respuesta" | Vuelve a preguntar con otras palabras |
| Los datos son de otro día | Repite el paso 1 y reinicia el portal |
| No hay internet | Usa el del celular, o la demo en local (ver [README.md](README.md)) |

## Al terminar

Terminal 1: `q` y Enter. Terminal 2: `Ctrl+C`.

Para dejar de pagar, borra todo lo desplegado en AWS: `./scripts/destruir.sh`.
