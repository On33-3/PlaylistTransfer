# Preguntas frecuentes

[English](FAQ.md) · **Castellano**

- [Usarla](#usarla)
- [Seguridad y privacidad](#seguridad-y-privacidad)
- [Avisos de Windows](#avisos-de-windows)
- [Los servicios](#los-servicios)
- [El proyecto](#el-proyecto)

## Usarla

### ¿Es gratis? ¿Dónde está la trampa?

Es gratis y no hay trampa: sin publicidad, sin cuenta propia, sin suscripción, y no junta ningún dato. Es software libre con licencia GPL-3.0: el código es público y nadie puede cerrarlo y venderlo.

### ¿Qué puede pasar?

Playlists y canciones que te gustan (favoritos de Tidal, «Me gusta» de YouTube Music, «Canciones que te gustan» de Spotify), en cualquier dirección entre Tidal, YouTube Music y Spotify. Una playlist puede ir a varios destinos a la vez, o a una nueva. No pasa álbumes, artistas seguidos ni podcasts.

### ¿Puede borrarme temas?

Una transferencia solo agrega: nunca quita nada, ni del origen ni del destino. Los temas se quitan solo en **Quitar repetidos**, y solo después de que confirmes en un diálogo que dice qué se va a quitar. Justo antes de quitar, la playlist se vuelve a leer; si cambió mientras tanto, no se quita nada.

Para ver qué haría una transferencia sin cambiar nada, usá **Probar sin cambiar nada**.

### Un tema no se encontró, o quedó con «?». ¿Por qué?

A propósito: la app prefiere decir «no encontrado» antes que agregar la canción equivocada. Un «?» quiere decir que encontró algo que puede ser otra versión (en vivo, acústica o remix): no se agrega sola, y al final decidís vos con **+ Agregar igual**. [Cómo decide si es "la misma canción"](README.es.md#cómo-decide-si-es-la-misma-canción) explica las reglas.

### ¿Por qué tarda con una playlist grande?

Busca de a un tema, con una pausa entre búsquedas, a propósito: pedirle miles de cosas juntas a un servicio puede hacer que limite tu cuenta. Una playlist grande lleva minutos. Si un servicio pide una pausa, la pantalla muestra una cuenta regresiva; si es larga, la app para, te dice hasta qué hora y la próxima vez sigue desde donde quedó en vez de empezar de cero.

### Mi transferencia se cortó a la mitad. ¿Empiezo de nuevo?

No. Lo que ya se buscó se guarda 7 días. Transferí la misma playlist al mismo destino y sigue desde ahí; la pantalla te lo dice. Desde que la app empieza a escribir en una playlist, Cancelar se oculta para que nunca quede a medias.

### ¿Cómo la desinstalo?

No tiene instalador. Usá **Ajustes › Borrar todo** (borra tus sesiones, el historial y los ajustes de esta compu; tus playlists no se tocan), cerrá la app y borrá su carpeta.

## Seguridad y privacidad

### ¿La app ve mis contraseñas?

No. Iniciás sesión en la página de cada servicio:

- **Tidal:** confirmás un código en la página de Tidal.
- **Spotify:** el inicio de sesión oficial de Spotify, con la app que creás en su panel.
- **YouTube Music:** se abre tu navegador con un perfil aparte; iniciás sesión ahí y la app guarda las cookies de youtube.com de ese perfil. Tu perfil de siempre no se usa. **Firefox es la excepción:** la app lee (sin cambiar nada) las cookies de youtube.com de tu perfil normal de Firefox.

### ¿Dónde quedan mis datos y quién los ve?

Solo en tu compu, en `%LOCALAPPDATA%\PlaylistTransfer`. La app no tiene servidores ni estadísticas: solo habla con los servicios de música que conectás. Las sesiones se guardan cifradas por Windows, atadas a tu usuario. [SECURITY.md](SECURITY.md) (en inglés) lista cada archivo.

### ¿Cómo sé que hace lo que dice?

El código es público, y cada descarga la arma GitHub Actions a partir de él, con un registro público y un código SHA-256 que podés comparar (y, desde la v0.4.4, un certificado de origen que se comprueba con la GitHub CLI). [TESTING.md](TESTING.md) (en inglés) explica cómo se prueba, incluida una prueba con cuentas reales antes de cada versión.

## Avisos de Windows

### Windows dice que puede ser peligrosa. ¿Es un virus?

No: Windows avisa porque todavía no está firmada digitalmente. Una firma se paga todos los años, y el programa gratuito para proyectos de código abierto al que se postuló (SignPath Foundation) pidió antes más visibilidad pública. En el README, [Avisos de Windows](README.es.md#avisos-de-windows) explica cada aviso y cómo comprobar tu descarga (código SHA-256, registro del armado, VirusTotal).

### El Control inteligente de aplicaciones la bloquea y no hay «Ejecutar de todas formas». ¿Qué hago?

El Control inteligente de aplicaciones (*Smart App Control*) solo deja abrir programas firmados o que Microsoft ya conoce, sin excepción para uno solo. Podés esperar una versión firmada, o apagarlo vos. Es tu decisión: no te pedimos que bajes la protección de tu compu por esta app.

### ¿Anda en Windows 10? ¿Mac? ¿Linux? ¿El celular?

Está hecha para Windows 10 y 11, y probada en Windows 11. Necesita Microsoft Edge WebView2, que un Windows actualizado ya trae. No hay versión para Mac, Linux ni celulares.

## Los servicios

### ¿Por qué Spotify pide Premium y una app propia?

Son reglas de Spotify desde 2026, no de la app: el dueño de una app de desarrollador necesita Premium, y cada app tiene hasta 5 usuarios. La app te guía para crear la tuya en **Conexiones › Spotify › Configurar**; es gratis.

### ¿Los servicios lo permiten?

Spotify se usa con su API oficial, con la app que creás vos. Tidal y YouTube Music se usan con dos librerías **no oficiales** de la comunidad: [tidalapi](https://github.com/EbbLabs/python-tidal) y [ytmusicapi](https://github.com/sigma67/ytmusicapi). No las hacen ni las respaldan esos servicios, y un cambio de su lado puede hacer que dejen de andar. Un servicio también podría limitar una cuenta que usa herramientas así. La app solo trabaja con tu propia biblioteca, con tu sesión y a un ritmo lento. Si tenés dudas, leé los términos de cada servicio: usar la app es tu decisión. PlaylistTransfer no está afiliado a Tidal, Google ni Spotify.

### Un servicio cambió algo y dejó de andar.

Puede pasar, sobre todo con Tidal y YouTube Music. Cada versión se prueba antes con cuentas reales. Si algo se rompe, [abrí un issue](../../issues/new/choose) (en castellano también).

### ¿Van a sumar Apple Music, Deezer o Amazon Music?

Por ahora no. La app está hecha para que un servicio sea un conector, sin tocar el resto. Si usarías alguno, contalo en [una idea](../../issues/new/choose).

### ¿Por qué no una página web en vez de un `.exe`?

Una página web necesitaría servidores que guarden tus sesiones de música. Que todo quede en tu compu es justamente la idea.

## El proyecto

### ¿Quién la hace?

Emmanuel Gaitan, que trabaja en QA. También es un proyecto de portfolio: [TESTING.md](TESTING.md) (en inglés) muestra cómo se prueba, de los riesgos a cada error encontrado.

### ¿Puedo ayudar?

Sí: avisar lo que no anda (con el [formulario de errores](../../issues/new/choose)) ya ayuda mucho. Las ideas también son bienvenidas. El código que se sume va con la misma licencia, GPL-3.0 o posterior.

### Encontré un problema de seguridad.

Por favor no lo publiques en un issue: [SECURITY.md](SECURITY.md) explica cómo reportarlo en privado.
