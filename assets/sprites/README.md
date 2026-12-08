# Sprite di Moriko (pixel art provvisoria, stile A)

Disegnati con il codice: `tools/genera_sprite.py` li rigenera tutti (`python3 tools/genera_sprite.py <cartella>`).
Sono sostituibili con sprite fatti a mano, purché rispettino questo formato.

## Formato
- Fotogrammi 32×32 px (oggetti: vedi `frame_size` in sprites.json), PNG con trasparenza.
- Un file per animazione: i fotogrammi sono **affiancati in orizzontale**, da sinistra a destra.
- **Ancora** (punto dei piedi a terra): x=16, y=30 del fotogramma. Si allinea alla linea del palco.
- I personaggi guardano **a destra**: per camminare a sinistra si specchia in orizzontale.
- Ingrandire solo per numeri interi (2×, 3×) con filtro *nearest*, mai sfumato.
- `sprites.json` elenca tutto: file, numero di fotogrammi, fps, se va in loop, descrizione.

## Personaggi (characters/)
| Forma | Fase | Animazioni |
|---|---|---|
| ghiandino | uovo | idle, wobble (sta per schiudersi), hatch (6 fotogrammi; l'ultimo lascia solo i gusci) |
| mokko | cucciolo | idle, walk, eat, sleep, happy, sad, sick, angry, bathe, wave, look, yawn, stretch, sit, sneeze, scratch, dance |
| mokkun | giovane | come mokko |
| hotaruppi | adulto, cura ottima | come mokko + glow (alone notturno; anche sleep ha l'alone) |
| kinopon | adulto, cura normale | come mokko |
| karepachi | adulto, trascurato | come mokko (occhi socchiusi brontoloni di base) |

Significato: idle = fermo (respira e sbatte le palpebre), walk = cammina, eat = mangia, sleep = dorme,
happy = salta contento, sad = triste con lacrima, sick = malato (pallido, sudato), angry = infastidito
(cliccato troppo), bathe = si lava con le bolle, wave = saluta (anche il saluto finale), look = guarda
sinistra / centro / destra (gioco "da che parte guardo?", un fotogramma per direzione).
Gesti da fermo: yawn = sbadiglia (anche quando si addormenta), stretch = si stiracchia (anche al
risveglio), sit = seduto a riposare, sneeze = starnuto (quando è un po' sporco), scratch = si gratta
la testa perplesso (quando si annoia), dance = balla con la musica. Sono facoltativi: un set di
sprite che non li ha usa al loro posto idle, happy, sleep o look.

## Oggetti (objects/)
poop (cacca da cliccare), ball (pallina), food_berry / food_acorn / food_dew (cibi), medicine,
shower (soffione con acqua, da trascinare), zzz (sopra la testa mentre dorme), heart (contento),
leaf_falling / acorn_falling (gioco della raccolta).

## Icone del menu (icons/, 16×16)
feed, clean, play, medicine, stats, light (notte), goodbye (saluto finale), egg (cova nuovo uovo).
