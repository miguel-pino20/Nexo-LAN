# Nexo-LAN

Ejecuta **Nexo-Lan.sh** en Linux o **Nexo-Lan.bat** en Windows con Python 3.10 o posterior y Tkinter. Selecciona un juego en la barra lateral. Pasa el cursor por su icono para ver el nombre. En **Configuración del juego** puedes guardar su carpeta y elegir entre **Nexo-LAN Online** y **Red local**. La cabecera muestra el perfil de Discord vinculado.

**Crear sala** abre las opciones del juego seleccionado. El cupo incluye al anfitrión. Most Wanted admite hasta cuatro puestos y SWAT 4 hasta dieciséis. En línea puedes publicar la sala o compartir el código de invitación directamente. Para unirte, selecciona una sala disponible o pega el código. El directorio de Nexo-LAN se actualiza cada cuatro segundos. **Finalizar sesión** libera tu puesto.

Los clientes de Nexo-LAN usan el puerto 47603 de Jellymangel mediante TCP para el listado y UDP para el encuentro. Los códigos anteriores siguen usando su coordinador original. En red local, las salas se anuncian por UDP en el puerto 47961 y el anfitrión recibe a los participantes en un puerto TCP asignado por el sistema. El catálogo `juegos.json` define el nombre, el máximo de jugadores y el puerto de juego cuando corresponde.

Para probar Nexo-LAN desde dos redes, comprueba que ambos clientes muestran dos participantes y un par con UDP directo. El estado verifica el enlace entre auxiliares. La integración del tráfico de partida depende de cada juego.

**Versión detectada** aparece en la configuración de cada juego. Nexo-LAN usa el SHA-256 del catálogo o la versión incluida en el ejecutable. Cuando solo puede identificar la compilación, muestra la fecha del encabezado de Windows y el comienzo de la huella. Para SWAT 4, selecciona la carpeta del juego o la carpeta `System`.

Para comparar instalaciones, copia el SHA-256 de un equipo al campo **SHA-256 de otro jugador (opcional)** del otro y pulsa **Validar ejecutable**. Si coinciden, ambos archivos `speed.exe` son idénticos. La prueba de carrera comprueba el funcionamiento del multijugador.

## Need for Speed Most Wanted (2005)

En **Configuración del juego**, selecciona la carpeta que contiene `speed.exe`. Nexo-LAN calcula su SHA-256 y lo compara con las huellas registradas en `juegos.json`. El catálogo incluye la huella de una copia 1.3 confirmada por su propietario.

En Linux, usa **Copiar prefijo de Lutris** en **Configuración del juego**. Pega el comando una vez en **Lutris → Configurar → Opciones del sistema → Prefijo del comando** de Most Wanted. Si ya tienes un prefijo, antepón el de Nexo-LAN al existente.

Entra a la misma sala de **Nexo-LAN Online** en ambos equipos y después pulsa **Jugar** en Lutris. Lutris conserva el runner y el prefijo del juego. Nexo-LAN prepara una red aislada y reenvía los puertos UDP 9999 y 3658 y TCP 9900 por el enlace directo o por Jellymangel de respaldo. Dentro de Most Wanted, usa **Create Server** en el anfitrión y **Join** en el invitado. UMU utiliza el runtime ya instalado durante la sesión. Fuera de una sala, el mismo acceso de Lutris inicia el juego en la red habitual.

Para que Nexo-LAN abra el juego al crear o unirte a la sala, elige una versión instalada en **Versión de Wine o Proton para el modo Online**. El launcher detecta Wine del sistema, los runners de Lutris y los Proton instalados, incluidos GE-Proton y Proton-CachyOS. Guarda la elección y usa esa versión dentro de una copia temporal del prefijo. Con Proton, el anfitrión usa UMU y su runtime instalado. Como invitado, Most Wanted arranca la versión seleccionada de Proton directamente para permitir los sockets raw dentro de la red aislada. **Lutris (inicio manual)** conserva la opción de abrir el juego desde Lutris.

El aviso **Abriendo juego…** se mantiene hasta que Nexo-LAN detecta la ventana del juego. En Linux, la detección de ventanas de Wine o Proton usa `wmctrl` en X11/XWayland. Si la ventana no se puede confirmar, el launcher muestra ese estado.

## Adaptador para juegos con descubrimiento LAN

En Fedora, `python3 adaptador_lan.py --comprobar` crea un TAP temporal en una red aislada y comprueba que un broadcast UDP llega al adaptador. Utiliza el controlador TUN/TAP incluido en Linux.

En Windows 10 y 11, **Nexo-Lan.bat** comprueba si está instalado **Nexo-LAN Juegos**. Si falta, ofrece instalarlo y Windows solicita permiso de administrador al aceptar. También puedes ejecutar **Instalar-Adaptador-Nexo.bat** junto a **Instalar-Adaptador-Nexo.ps1**. El instalador verifica el SHA-256 del paquete oficial firmado TAP-Windows6. Puedes comprobar la instalación con `python adaptador_lan.py --comprobar`.

Los juegos que requieren este adaptador bloquean **Crear sala** y **Entrar a la sala** en modo Online hasta que la comprobación pase. El botón **Preparar adaptador** abre el instalador de Windows o una terminal en Linux. En Linux, el asistente usa el gestor disponible de Fedora, CachyOS/Arch, Ubuntu/Debian u openSUSE para instalar solo las utilidades que falten y carga `tun` si hace falta. Si el kernel o la política del sistema impiden crear la red aislada, la prueba muestra el error.

En Windows, para probar Most Wanted Online, selecciona la carpeta de `speed.exe` y cierra el juego antes de crear o unirte a una sala. Acepta el permiso de administrador para que el auxiliar prepare **Nexo-LAN Juegos**. Nexo-LAN abre `speed.exe` con los permisos del usuario. En el anfitrión, Nexo-LAN cambia temporalmente el destino predeterminado de `%%bind` en `ADDR` de `server.cfg` a `10.79.4.254` para elegir la interfaz TAP. Conserva `TRUST_MATCH` sin cambios. Al cerrar recupera el original. Si editas el archivo durante la partida, conserva tu edición y la copia `server.cfg.antes-nexo-lan` para revisión. Al finalizar la sala, el auxiliar retira la dirección y las reglas de red temporales.

El adaptador se puede reutilizar con otros juegos. Cada integración puede definir sus puertos en `trafico_lan` de `juegos.json`. La conexión y el arranque sobre TAP-Windows6 requieren una prueba en Windows.

## Blur (2010)

En **Configuración del juego**, activa una vez **Reservar UDP por NAT-PMP** en cada equipo, tanto anfitrión como invitado. Nexo-LAN recuerda la opción y solicita al router el puerto UDP de cada sala online. Renueva la reserva a mitad de su duración y la libera al salir. Si el router no admite NAT-PMP, la sala sigue funcionando con el método habitual.


En **Configuración del juego**, selecciona la carpeta que contiene `Blur.exe`. Si el ejecutable carece de un recurso de versión propio, el panel muestra la fecha de la cabecera de Windows y el SHA-256 para comparar copias.

En **Nexo-LAN Online**, prepara el adaptador y crea o entra en una sala. En Linux elige Wine o Proton en la configuración para el arranque automático. Dentro de Blur, el anfitrión crea la partida LAN y los demás la buscan en ese mismo menú. Mantén abierta la sala de Nexo-LAN durante la carrera. El puente admite difusión y tráfico UDP en 3074 y 50001. Ambos equipos deben actualizar Nexo-LAN. Jellymangel coordina la sala y el juego requiere UDP directo entre los participantes. Antes de buscar partida comprueba que aparezca un par directo por cada rival.

En **Red local**, Nexo-LAN coordina salas de hasta veinte jugadores. Abre Blur desde su acceso habitual y usa el menú LAN del juego para crear la carrera o unirte a ella.

## Warcraft III y The Frozen Throne

Selecciona una vez la carpeta común que contiene `war3.exe`. Nexo-LAN lee la versión y el SHA-256 de ese ejecutable compartido. Cada edición tiene su propio listado y sus propios códigos de sala. Abre la edición correspondiente desde su acceso habitual y crea la partida desde el menú de red local del juego.

## Saint Seiya Soldiers’ Soul

Nexo-LAN incluye su propio cliente de Saint Seiya y guarda su configuración por separado. Las invitaciones de la modalidad clásica empiezan por `nexo/`. Para usar su transporte QUIC instala las dependencias de `ssss_integrado/requirements-descubrir.txt` con el Python que ejecuta Nexo-LAN.

En **Configuración del juego**, usa **Examinar…** para elegir la carpeta que contiene `SSSS.exe`. El mismo panel permite seleccionar el modo, preparar la red local, descargar la partida base, aplicar monedas y restaurar la configuración de sala. Selecciona una instalación que ya tenga `steam_api.dll` y `steam_settings`. Al cerrar Nexo-LAN, el launcher espera a que su cliente interno termine la sesión.

## Discord de Nexo-LAN

Todos los juegos comparten la sesión indicada por **Vincular Discord** en la cabecera. La API predeterminada es `https://jellymangel.ddns.net/nexo`. Se puede indicar otra mediante `NEXO_API_URL`. Usa una instancia con aplicación de Discord, sesiones, base de datos y directorio propios. El Auxiliar-SSSS independiente mantiene su propia configuración.

En Discord Developer Portal, registra `https://jellymangel.ddns.net/nexo/v1/discord/retorno` en **OAuth2 → Redirects**. Para el servicio instalado en Jellymangel, carga las credenciales mediante `ssh -t Jellymangel /usr/local/sbin/nexo-configurar-discord`. El secreto se guarda en `/etc/nexo-discord.env` en el servidor. La ruta `/nexo/salud` muestra si el servicio cargó las credenciales.
