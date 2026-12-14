# A.SPEC 0089 — Zellij Ultra Lazy: fast path VTE/Grid para runs ASCII

> `risk: normal` — Optimiza el parseo VTE y creación de celdas ASCII en el fork
> experimental `~/.local/src/zellij-lazy` sin cambiar el binario original.
> `owner: agente implementador` · `approver: Lucas (humano solicitante)`.

## WHY

En Zellij Ultra Lazy el coste residual dominante en pestañas ocultas con
`opencode` trabajando es el parseo VTE byte a byte y la creación de celdas en
`Grid`. La salida de TUI contiene largos runs de texto ASCII imprimible; pasar
cada byte por el autómata completo de `vte::Parser` y calcular el ancho Unicode
por carácter es trabajo redundante.

## WHAT

1. `TerminalPane` mantiene un estado ground conservador del parser VTE
   (`Ground`, `Escape`, `Csi`, `Osc`, `OscEscape`, `String`, `StringEscape`).
2. En estado `Ground`, los bytes ASCII imprimibles (`0x20..=0x7e`) se procesan
   como runs directos contra `Grid::print`, sin alimentar `vte::Parser` byte a
   byte. Cualquier byte de escape, control o no ASCII sigue por el parser VTE.
3. `Grid::print` usa `TerminalCharacter::new_singlewidth_styled` para ASCII
   imprimible (ancho 1 conocido), evitando `UnicodeWidthChar::width`.
4. Las consultas de terminal (DSR/DA/OSC/etc.) siguen pasando por el parser
   real; al detectar `pending_forwarded_queries` se detiene el procesamiento y
   se conservan los bytes restantes en `pending_pty_input` en orden.
5. Si una pestaña/panel está oculta, se mantiene el parseo VTE/Grid (no hay
   parseo diferido) pero sin dirty-tracking visual.

## SCOPE

- `zellij-server/src/panes/terminal_pane.rs`
- `zellij-server/src/panes/grid.rs`
- Documentación del fork en `~/.local/src/zellij-lazy/ZELLIJ_LAZY.md`

## OUT OF SCOPE

- Parseo diferido de bytes PTY.
- Cambiar protocolo IPC, configuración o binario original de Zellij.
- SIMD.
- Descartar o reordenar bytes ANSI.

## CONTRACT

- Runs ASCII imprimibles en ground producen celdas idénticas a alimentar
  `vte::Parser`.
- Secuencias CSI/OSC/DCS/APC/PM/SOS, UTF-8 y controles se siguen enviando al
  parser VTE; el estado ground sólo se recupera en finales válidos/terminadores.
- Consultas de terminal reciben respuesta y bytes posteriores quedan intactos.
- `dump-screen --full` ANSI es idéntico al Zellij 0.44.3 original en el probe
  determinista.

## INVARIANTS

```yaml
invariants:
  - No se pierde ni reordena ningún byte PTY.
  - Scrollback y estado de terminal se conservan.
  - Respuestas DSR/DA/OSC siguen funcionando.
  - El estado ground no se asume dentro de secuencias de escape/OSC/string.
  - Clientes ocultos no generan frames y las pestañas ocultas no programan render.
  - Las sesiones sincere-clarinet y rectangular-viola no se tocan.
```

## VERIFICATION

```bash
cd ~/.local/src/zellij-lazy
cargo check --release -j 2
cargo build --release -j 2
~/.local/bin/zellij-ultra-lazy --version
python3 /tmp/opencode/test_fidelity.py zellij original
python3 /tmp/opencode/test_fidelity.py ~/.local/bin/zellij-ultra-lazy ultra
diff -u /tmp/opencode/fid-original.txt /tmp/opencode/fid-ultra.txt
python3 /tmp/opencode/test_query.py ~/.local/bin/zellij-ultra-lazy ultra
/tmp/opencode/run_suite.sh ~/.local/bin/zellij-ultra-lazy ultra quick
```

## ROLLBACK

- Revertir el commit del fast path; no hay migraciones ni cambios de formato.
- Reinstalar el binario anterior `~/.local/bin/zellij-ultra-lazy` si aplica.

## Change Surface

```yaml
change_surface:
  allowed:
    - A-SPECS/0089-zellij-vte-grid-fastpath.md
    - ~/.local/src/zellij-lazy/zellij-server/src/panes/terminal_pane.rs
    - ~/.local/src/zellij-lazy/zellij-server/src/panes/grid.rs
    - ~/.local/src/zellij-lazy/ZELLIJ_LAZY.md
  prohibited:
    - ~/.local/bin/zellij
    - /run/user/1000/zellij/contract_version_1/sincere-clarinet
    - /run/user/1000/zellij/contract_version_1/rectangular-viola
```

## Blast Radius

```yaml
blast_radius:
  direct: [parser VTE de paneles terminal, Grid de celdas]
  indirect: [render ANSI, scrollback, consultas de terminal, pestañas ocultas]
  must_not_affect: [binario original zellij, sesiones de producción]
```
