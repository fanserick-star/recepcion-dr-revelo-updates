# Auditoría de configuración y recuperación — 12 de diciembre de 2026

## Alcance
Revisión estática selectiva de Recepción 5.0.66, Historia 1.4.132 (main 15492b369b284e9158fc010e8d85886530857551), Recovery 3.0.1 preview (666e6d0428b4beb811edcb4cd406c803dce4ac33). Build aislado 48981259218 aprobado. No acceso a .env reales, PCs, certificados, pacientes, ni credenciales. No pruebas de APIs productivas ni modificación de aplicaciones. El respaldo integral se mantiene como última etapa.

## Inventario y hallazgos
| Área | Origen comprobado | Estado en Recovery 3.0.1 / acción |
|---|---|---|
| Neon Recepción | core_runtime.py, DATABASE_URL | Captura, validación del destino y SELECT 1; falta comprobar esquema/permisos y credencial real. |
| Neon Historia | historia_bridge.py, cloud_sync.py, neon_return_settings.py | Captura URL por rol, oficial/emergencia; verificar roles restringidos y destino activo efectivo. Recepción prioriza data/historia_neon_selection.json; .env por sí solo no garantiza selección correcta. No copiar historia_neon_pending.json ni ejecutar un cambio pendiente. |
| WhatsApp/Meta | core_runtime.py, clinical_delivery_config.py, clinical_study_delivery_send.py | Captura de plantillas y credenciales, modo Cloud activado/local desactivado. Estado portal y GET del número no prueban plantilla aprobada ni entrega. Validar Worker/gateway y estado de configuración sin despachar. |
| Cloudflare R2 | clinical_delivery_config.py, clinical_delivery.py | Captura y listado autenticado. No prueba permisos de PUT/DELETE ni lifecycle de 7 días; verificar de forma no destructiva donde sea posible. |
| AZUR | core_runtime.py, reception_azur_readonly.py | Captura claves de consulta y emisión, prueba GET de consulta. No equivale a validar permisos de emisión. Mantener AZUR_LIVE_EMISSION=0 hasta puesta en servicio controlada. |
| Bendo | reception_payment_terminal_config.py DP_ENV | 19 claves ausentes de allowlist (RP_DATAPHONE_PROVIDER, MODEL, ENVIRONMENT, API_BASE_URL, API_KEY, MERCHANT_ID, TERMINAL_ID, AUTH_HEADER, AUTH_SCHEME, HEALTH_PATH, CREATE_PAYMENT_PATH, STATUS_PATH_TEMPLATE, CREATE_BODY_TEMPLATE, RESPONSE_ID_FIELD, RESPONSE_STATUS_FIELD, APPROVED_VALUES, DECLINED_VALUES, WEBHOOK_PUBLIC_URL, WEBHOOK_SECRET). Preservar si configuradas; verificar solo GET oficial de salud sin redirecciones ni cobros. No asumir integración activa. |
| Agenda | core_runtime.py | Tokens y URL capturados, disponibilidad web no valida permisos. Confirmafy es enlace externo; no recuperar sesiones/cookies del navegador. No copiar AGENDA_CLOUD_KEYS_SYNCED_SHA como prueba de sincronización. |
| Preferencias Recepción | core_runtime.py data/app_settings.json, launcher_settings.json | No capturadas. Exportar solo campos tipados y seguros. Revalidar impresora, modo WebView; no copiar estado de ejecución ni nombre de PC. |
| Facturación nocturna | reception_night_close.py data/night_closing_4888.json | No capturada. Conservar intención y horario, no reproducir estado de ejecución; inicio desactivado y reconciliar reservas en Neon antes de habilitar. |
| TV | reception_tv_common.py, reception_tv_media.py, reception_tv_service.py data/tv_turnos/config.json | No capturada. Configuración de voz, sonido, publicidad y emparejamiento. No clonar estado de turnos ni credenciales de emparejamiento a dos estaciones activas; definir reconexión segura. Videos publicitarios aparte. |
| Archivos clínicos | clinical_video_library.py, clinical_delivery.py | CLINICAL_VIDEO_BACKUP_DIR no capturado; ruta específica de máquina/volumen, revalidar. Originales, índices, cola y auditoría quedan en respaldo integral. |
| Firma | Historia firma_electronica.py data/firma_electronica/ | Certificado PKCS#12 y config fuera de .env; clave recordada en DPAPI de usuario Windows, no portable a usuario/PC nueva. Recuperación exige certificado original y autorización del titular; no extraer ni debilitar DPAPI. |
| Impresión Historia | documentos_clinicos.py local_settings | prescription_printer y certificate_printer en SQLite local; extraer solo preferencias, no copiar BD en fase configuración. clinic_settings se sincroniza con Neon. |
| LAN | historia-clinica/app/lan_bridge.py, recepcion/app/historia_lan_transport.py | CLINICAL_DELIVERY_LAN_SECRET capturado si existe en ambos roles. Validar coincidencia sin divulgar valor; autodetección y reglas firewall privadas; no clonar cachés, colas ni direcciones obsoletas. |
| Dependencias | Historia requirements.txt, firma_electronica.py, clinical_delivery.py, clinical_vlc_player.py | pyHanko/qrcode están en requirements; Recovery solo detecta VLC/FFmpeg y PATH no cubre todos los lugares de la app. Instalar/comprobar multimedia, Edge/WebView2, drivers y dependencias reales del canal. |

## Defectos del instalador que bloquean generación definitiva
1. Captura .env allowlist solamente; carece de inventario de presencia de grupos requeridos, manifiesto de cobertura y reporte sin valores. Los paquetes pueden generarse con solo URLs Neon y dar falsa sensación de completitud. Añadir resultado presente/faltante/no aplica por integración, sin imprimir valores.
2. Validar roles de Neon Recepción/puente/doctor y configuración cruzada entre paquetes, destino activo oficial/emergencia y ausencia de cambio pendiente. El código actual valida host pero no distingue permisos, rol o esquema.
3. Exportación de 19 claves datáfono y preferencias seleccionadas; tratar claves no reconocidas como nombres a revisar, nunca exportarlas indiscriminadamente. No clonar directorios data completos ni estados temporales.
4. Proteger paquetes: Base64 + SHA-256 no cifra ni autentica. El medio debe estar cifrado bajo custodia del administrador. La copia sin código puede ser usada por quien la obtenga. No generar ni publicar credenciales reales en GitHub, logs o chats.
5. Verificar configuración con parsers reales de cada app; cloud_sync._load_env interpreta .env sin decodificar escapes como python-dotenv. Probar roundtrip con comillas, barras y caracteres especiales. Revisar .env ACL de Windows, directorio temporal y cierre inesperado.
6. Separar instalación técnica y puesta en servicio clínica. El modo público no tiene credenciales; no abrir producción sin validar. La instalación puede dejar carpeta parcial tras un error de dependencias; diseñar reanudación sin sobrescribir datos. Verificar que no haya dos estaciones activas con emisión/entrega duplicadas.
7. Automatizar pruebas de cobertura contra manifiestos actuales, no solo una lista histórica. Verificar paquetes reales localmente mediante resumen sin secretos, luego simulacro en Windows limpio y pruebas controladas sin facturar/cobrar/enviar.

## Orden siguiente
A. Completar exportador y diagnóstico de configuración por rol (solo configuración). B. Generar paquetes en las PCs existentes, con medio seguro. C. Dependencias y dispositivos. D. Firma y puesta en servicio controlada. E. Simulacro. F. Respaldo integral cifrado, al final. No publicar ni desplegar cambios a producción desde esta auditoría.

## Decisión posterior del usuario
Firma queda a cargo del doctor con su archivo y contraseña; no es bloqueo para el instalador. TV nueva: asistente local de instalación y diagnóstico en Recovery 3.0.2, sin migrar automáticamente identidad ni activar voz privada. Validación física pendiente. Mantener resto de hallazgos y respaldo integral al final.
