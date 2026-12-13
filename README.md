# Nexo-LAN

Ejecuta **Nexo-Lan.sh** en Linux o **Nexo-Lan.bat** en Windows con Python 3.10 o posterior y Tkinter. Selecciona un juego en la barra lateral. Pasa el cursor por su icono para ver el nombre. En **Configuración del juego** puedes guardar su carpeta y elegir entre **Nexo-LAN Online** y **Red local**. La cabecera muestra el perfil de Discord vinculado.

**Crear sala** abre las opciones del juego seleccionado. El cupo incluye al anfitrión. Most Wanted admite hasta cuatro puestos y SWAT 4 hasta dieciséis. En línea puedes publicar la sala o compartir el código de invitación directamente. Para unirte, selecciona una sala disponible o pega el código. El directorio de Nexo-LAN se actualiza cada cuatro segundos. **Finalizar sesión** libera tu puesto.

Los clientes de Nexo-LAN usan el puerto 47603 de Jellymangel mediante TCP para el listado y UDP para el encuentro. Los códigos anteriores siguen usando su coordinador original. En red local, las salas se anuncian por UDP en el puerto 47961 y el anfitrión recibe a los participantes en un puerto TCP asignado por el sistema. El catálogo `juegos.json` define el nombre, el máximo de jugadores y el puerto de juego cuando corresponde.

Para probar Nexo-LAN desde dos redes, comprueba que ambos clientes muestran dos participantes y un par con UDP directo. El estado verifica el enlace entre auxiliares. La integración del tráfico de partida depende de cada juego.

## Saint Seiya Soldiers’ Soul

Mantén **Auxiliar-SSSS** junto a **Nexo-LAN** o define `NEXO_SSSS_DIR` con la ruta del auxiliar. Al elegir **Saint Seiya Soldiers’ Soul**, Nexo-LAN abre el auxiliar en segundo plano y usa el perfil de la cabecera. El directorio en línea pertenece a Nexo-LAN. Las invitaciones empiezan por `nexo/` y se comparten con otros usuarios del launcher. Se pueden crear salas de dos a cuatro jugadores y elegir si se publican.

En **Configuración del juego**, usa **Examinar…** para elegir la carpeta que contiene `SSSS.exe`. El mismo panel permite seleccionar el modo, preparar la red local, descargar la partida base, aplicar monedas y restaurar la configuración de sala. Nexo-LAN prepara la carpeta al seleccionarla, al abrir la configuración o, si hace falta, al iniciar una sala. Al cerrar Nexo-LAN, el launcher espera a que el auxiliar termine su sesión.

## Discord de Nexo-LAN

Todos los juegos comparten la sesión indicada por **Vincular Discord** en la cabecera. La API predeterminada es `https://jellymangel.ddns.net/nexo`. Se puede indicar otra mediante `NEXO_API_URL`. Usa una instancia con aplicación de Discord, sesiones, base de datos y directorio propios. El Auxiliar-SSSS independiente mantiene su propia configuración.

En Discord Developer Portal, registra `https://jellymangel.ddns.net/nexo/v1/discord/retorno` en **OAuth2 → Redirects**. Para el servicio instalado en Jellymangel, carga las credenciales mediante `ssh -t Jellymangel /usr/local/sbin/nexo-configurar-discord`. El secreto se guarda en `/etc/nexo-discord.env` en el servidor. La ruta `/nexo/salud` muestra si el servicio cargó las credenciales.
