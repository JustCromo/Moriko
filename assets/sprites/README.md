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

## Novità v4

### Oggetti nuovi (objects/)
| Oggetto | Dimensione | Fotogrammi | fps | Loop | Uso |
|---|---|---|---|---|---|
| butterfly | 12×12 | 4 | 8 | sì | farfallina di lato, guarda a destra |
| plant_1 … plant_4 | 16×24 | 2 | 2 | sì | orto: seme → germoglio → bocciolo → fiore, tutti sulla stessa zolla |
| plant_thirsty | 16×24 | 1 | – | no | da disegnare SOPRA la pianta quando ha sete (terra secca e gocciolina) |
| watering_can | 16×16 | 2 | 4 | sì | annaffiatoio che versa |
| book | 16×16 | 2 | 2 | sì | libro delle favole aperto |
| treasure_pebble, _feather, _flower, _pinecone, _clover, _crystal | 12×12 | 1 | – | no | tesoretti |

### Icone nuove (icons/, 16×16)
garden (vasetto con germoglio), story (libro con lunetta), seed (ghianda nella terra),
watering_can (annaffiatoio), bloom (fiore da raccogliere).

### Paesaggi (backgrounds/, sezione `backgrounds` in sprites.json)
Sfondo del riquadro verticale dove vive Moriko nell'app.
- 75×100 px, PNG **opaco**, 1 fotogramma; l'app li ingrandisce 4× con filtro nearest.
- Un paesaggio per linea: **bosco** (muschio), **ruscello** (ruscello), **collina** (roccia).
- 4 stagioni (spring, summer, autumn, winter) × 3 momenti (day, dusk, night) = 36 immagini.
  Nome: `backgrounds/<paesaggio>_<stagione>_<momento>.png`.
- Regole di composizione (rispettate in tutte e 36):
  - terreno piatto e continuo da y=84 a y=99 su tutta la larghezza; i piedi di Moriko stanno su **y=88** (`ground_y`);
  - zona centrale x 12–63, y 40–88 libera da oggetti alti o contrastati: alberi, canne, massi e cristalli stanno ai lati;
  - niente in primo piano; colori morbidi e più chiari dei personaggi (foschia leggera);
  - stessa linea dell'orizzonte e stesse proporzioni in tutte le immagini: cambiano solo colori e decorazioni.
- Luci che restano accese di notte: luna e stelle, lucciole d'estate, punte dei cristalli della collina.

### Anteprime
```
python3 tools/anteprima.py . 3 mokko,puru,koro personaggi.png
python3 tools/anteprima.py . --oggetti oggetti.png
python3 tools/anteprima.py . --paesaggi paesaggi.png
```
