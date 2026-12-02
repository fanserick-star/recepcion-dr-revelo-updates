# Dr. Revelo TV — piloto LAN
Aplicación Android TV nativa que abre el /TV existente en un WebView local, conservando el sistema de turnos, publicidad y audio verificado. Compatible con mando: Atrás/Menú permite cambiar IP o salir. Solo IP privada y puerto explícito; no se instala ninguna interfaz JavaScript nativa privilegiada.

## Compilar
Android SDK platform 35 y build-tools 35.0.0, JDK 17, zip: `bash tv-android/build.sh`. El archivo de prueba es `tv-android/build/out/dr-revelo-tv.apk`. La firma generada por defecto es de piloto; no garantiza actualización entre compilaciones. Para producción, conservar el mismo almacén de claves privado y aumentar versionCode. Nunca subir la clave a GitHub.

## Distribución
Verificar la firma y el SHA-256; copiar el APK verificado a `recepcion/app/data/tv_turnos/dr-revelo-tv.apk` en la PC de recepción. Abrir en el televisor la dirección LAN mostrada en el panel, sustituyendo /TV por /TV-APK. Autorizar únicamente la instalación de esta fuente, confirmar manualmente y volver a deshabilitar la autorización. No instala silenciosamente. La instalación piloto no reemplaza Fully Kiosk automáticamente; cerrar Fully antes de probar para evitar duplicar avisos. 

## Límites
Modo institucional / publicidad existente. El menú Atrás/Menú ofrece también Televisión / Zapping experimental: requiere autorización de superposición, inicia un servicio foreground y sale al launcher para abrir Zapping manualmente. La primera lectura y toda reconexión son silenciosas; solo nuevos llamados explícitos se muestran. Abrir la APK detiene el servicio. No se garantiza superposición en aplicaciones protegidas ni reproducción de voz hasta probar la Riviera. No se habilita remotamente ni cambia aplicaciones sin interacción del usuario. No cambiar la TV en servicio hasta validar voz, campana, recuperación LAN, suspensión, mando y una única pantalla activa. Para regresar, cerrar esta app y abrir Fully con la URL original.
