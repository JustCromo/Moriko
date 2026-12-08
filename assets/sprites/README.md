# Sprite di Moriko (pixel art provvisoria, stile A)

Disegnati con il codice: `tools/genera_sprite.py <cartella>` li rigenera tutti.
Sostituibili con sprite fatti a mano, purché rispettino questo formato.

## Formato
- Fotogrammi 32×32 px (oggetti: vedi `frame_size` in sprites.json), PNG con trasparenza.
- Un file per animazione, fotogrammi **affiancati in orizzontale** da sinistra a destra.
- **Ancora** (piedi a terra): x=16, y=30 del fotogramma.
- I personaggi guardano **a destra**: per andare a sinistra si specchia in orizzontale.
- Ingrandire solo per interi (2×, 3×) con filtro *nearest*.
- `sprites.json` elenca tutto (file, fotogrammi, fps, loop, descrizione) e, sotto `lines`, le tre linee evolutive.

## Linee evolutive (`lines` in sprites.json)
| Linea | Uovo | Cucciolo | Giovane | Adulto: cura ottima | Adulto: normale | Adulto: trascurato |
|---|---|---|---|---|---|---|
| muschio | ghiandino | mokko | mokkun | hotaruppi | kinopon | karepachi |
| ruscello | gocciolo | puru | pururin | kawappi | hasupon | doromochi |
| roccia | geodino | koro | korokko | kirarin | iwamaru | sabikko |

Le forme "trascurate" (karepachi, doromochi, sabikko) hanno sempre gli occhi socchiusi brontoloni.
Hotaruppi e Kirarin brillano di notte (animazione `glow`, e `sleep` con alone).

## Animazioni
- Uova: idle, wobble (sta per schiudersi), hatch (6 fotogrammi; l'ultimo lascia solo i gusci).
- Tutte le altre forme: idle, walk, eat, sleep, happy, sad, sick, angry, bathe, wave, look,
  yawn, stretch, sit, sneeze, scratch, dance (+ glow per hotaruppi e kirarin).

## Oggetti e icone
objects/: poop, ball, food_berry, food_acorn, food_dew, medicine, shower, zzz, heart, leaf_falling, acorn_falling.
icons/ (16×16): feed, clean, play, medicine, stats, light, goodbye, egg.
