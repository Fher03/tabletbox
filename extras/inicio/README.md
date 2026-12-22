# Páginas propias para PhoneBox

Seis vistas para la tablet (Inicio, Ventanas, Atajos, Procesos, Claude y Ajustes) hechas con widgets `html`, y un puente que las conecta con la computadora. Pensadas para Fedora con Hyprland y Spotify en Flatpak.

## Instalar o actualizar

```sh
python3 instalar.py
```

Se puede repetir. Conserva los demás ajustes y deja una copia en `~/.config/PhoneBox/config.json.antes-inicio-*`. Instala el servicio de usuario `phonebox-puente` en `~/.local/opt/phonebox-inicio`.

Hay que hacer a mano, una sola vez:

- Agregar `phonebox-cola.js` a `extensions` en la configuración de Spicetify. Sin ella hay canción y controles, pero no cola.
- Para el modo junta, agregar al `IpcHandler` de `~/.config/hypr/quickshell/shell.qml`:

  ```qml
  function focus(on: bool): void {
      Style.settings = Object.assign({}, Style.settings, {focus: on});
      shell.send('setting', 'focus', on);
  }
  ```

## Archivos

| Archivo | Qué es |
| --- | --- |
| `*.src.html` | Una vista cada uno |
| `base.css`, `base.js` | Estilo, animaciones, navegación y temas compartidos |
| `puente.py` | Servicio: Spotify, ventanas de Hyprland, atajos, memoria y cuentas |
| `construir.py` | Une cada vista con su base |
| `demo.js` | Datos de muestra; no se instala |

Para ver las vistas sin tablet: `python3 construir.py demo <carpeta>` y abrir `<carpeta>/inicio.html?tema=jarvis`.

## Agregar un tema

Todos parten de la estructura de Aurora y solo cambian el estilo.

1. Agregar una entrada en `temas.json` con `id`, `nombre`, `vars` y, si la luz no debe seguir a la portada, `matiz`.
2. Para cambiar letra o formas, crear `temas/<id>.css` con las reglas dentro de `:root[data-tema=<id>]`. Una fuente `temas/<nombre>.woff2` se incluye con `url(__FUENTE:<nombre>__)`.
3. Ejecutar `python3 instalar.py`.

## Si un botón de la tablet no hace nada

`journalctl --user -u phonebox -u phonebox-puente`. «orden no válida» significa que el atajo se registró mal.

## Fuentes

Sora, Chakra Petch y Saira, con licencia SIL Open Font License 1.1.
