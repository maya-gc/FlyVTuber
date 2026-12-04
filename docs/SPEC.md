# SPEC — cérebro da mosca → avatar

Referência técnica (o guia de uso é o README).

## Meta
Conectoma real Drosophila (FlyWire 783) dirige QUALQUER personagem VTuber (VRM/humanoide). Estímulo → neurônios sensoriais → LIF cérebro inteiro → neurônios descendentes (DN) → comportamento mosca → comando do avatar → Warudo (Brain Link).
Treino = plasticidade só corpo cogumelo (KC→MBON, sinal dopamina DAN). Resto conectoma FIXO (= a mosca).
Mosca aprende VALÊNCIA (atração/aversão) por condicionamento clássico — não truques arbitrários.

## Onde
Pacote único `flyvtuber/` (um processo, um servidor):
- `brain/` connectome, lif, neurons (+ groups.json), brain, behavior, command, stimuli, plasticity, trainer, atlas, prepare.
- `avatar/` profile (emoção→expressão), brainlink (cliente Warudo), warudo (pipeline), vrm (leitura VRM), capture (PNG), FlyVTuberBridge.cs.
- `live/` engine (tempo real + cópia de treino), queue, reflexes, chat (regras + Twitch IRC), session, presets, demo.
- `web/` server (stdlib), panel.html, overlay.html.  `app.py` monta tudo; `__main__.py` = CLI; `diag.py` = galeria/diagnóstico/bench/personagens.
- Dados: `data/flywire/raw/*.csv.gz` (ou env `FLYWIRE_DIR`); caches em `data/cache/` (W, atlas, reflexos).
- Estado do usuário: `state/` (memoria/, personagens/, presets/, config.json). Logs: `logs/`.
- Testes: `tests/` (pytest; `-m "not slow"` = rápidos).

## LIF (Shiu et al. 2024, model.py conferido)
v_0 −52 mV, v_rst −52, v_th −45, t_mbr 20 ms, tau 5 ms, t_rfc 2.2 ms, t_dly 1.8 ms, w_syn 0.275 mV, Poisson r_poi 150 Hz × peso w_syn·f_poi (f_poi 250), dt 0.1 ms.
dv/dt = (v_0 − v + g)/t_mbr; dg/dt = −g/tau; integração exata. Event-driven numpy/scipy (só neurônios fora do repouso).
W[post,pre] = Σ sinal(nt)·syn_count por par; GABA/GLUT −1, resto +1; pares ≥ 5 sinapses. 134 181 neurônios, 2,7 M pares.
Velocidade: ~3–4 s por 1 s simulado (açúcar), ~11 s (looming) — por isso os reflexos gravados (seção Live).

## Grupos (por cell type, nunca fatia de índice)
Entrada: `sugar` (20 ids Shiu), `bitter` (sub_class), `looming_l/_r` (LC4+LPLC2 por lado; bilateral satura), `antenna_touch` (JO-F), `upn` + `pn_glomeruli` (PN uniglomerular por glomérulo).
Saída: `escape` DNp01 · `turn_l/_r` DNa01/DNa02 por lado · `feed` MN9 (id Shiu, tipo CB0701) · `groom` DNg84 (data-driven) · `orient` DNb05 (hipótese) · `walk` DNp09 · `fly` DNg02_* · `backward` MDN.
MB: `KC`, `MBON`, `MBON_approach` (entrada PPL1 > PAM), `MBON_avoid` (PAM > PPL1), `DAN_reward` PAM, `DAN_punish` PPL1.

## Validado no LIF (testes slow)
sugar → MN9 ~90–108 Hz · bitter+sugar → MN9 ~0 · looming_l → GF + vira à direita (contralateral) · touch → DNg84.

## Olfato / pistas
LIF espalha atividade no lobo antenal (todos KC disparam p/ qualquer odor: sem APL/gap realistas). Então código de pista = PN dos glomérulos → KC via pesos reais do conectoma + k-WTA 5% (APL). Evento (`!pizza`) → 3 glomérulos por SHA-256 → ~258 KC (sobreposição entre eventos < 5%). KC do código recebem Poisson 100 Hz.

## Comportamento → BrainCommand
Decoder: taxa/referência por DN (escape 40, feed 60, groom 60, orient 120, walk/fly 40, turn 30 Hz); vence maior ≥ 0,15; fuga tem prioridade; amargo sem alimentação → reject; |valência MB| ≥ 0,25 → attracted/averse.

| comportamento | emotion | gesture |
|---|---|---|
| idle | neutral | idle_breathing |
| walk | confident | none |
| turn_l / turn_r | thinking | look_left / look_right |
| escape | surprised | shake_head (asas 1.0) |
| feed | happy | nod |
| reject | sad | shake_head |
| groom | confused | shrug |
| fly | excited | celebrate |
| orient | confident | point |
| attracted | happy | wave |
| averse | sad | shake_head |
steer = 2 + 2·(turn_r − turn_l)/(soma) → 0..4. thinking = idle com cérebro ativo.

## Treino (MB)
f_kj ← clip(f_kj − η·a_k·d_j), η 0,3. a_k = KC no código da pista. d_j = Σ A[j,d]·taxa_DAN_d (A = |W DAN→MBON| normalizado). Peso = conectoma × f.
attracted: pista + PAM 150 Hz → MBON_avoid ↓. averse: pista + PPL1 → MBON_approach ↓.
Valência = 2·(queda rel. MBON_avoid − queda rel. MBON_approach) vs resposta ingênua. 5 pareamentos → |val| ≈ 1; acerto 92% (p < 1e-4).
Intensidade = Hz da dopamina (`us_hz`, 150 padrão; 50 Hz → aprende devagar, ~0,7). Extinção = pista sem reforço: f das sinapses da pista recupera `rate` (0,25) por ensaio. Esquecer = f da pista ← 1. Memória por evento (alvo, valência, ensaios, curva) em `cache/trainer_state.json`; pesos em `cache/mb_weights.npz`.

## Personagem (qualquer um)
Perfil `characters/<nome>.json`: emoção → lista de expressões do modelo (sinônimos conservadores VRM/VRoid/JP; ignora No*). Neutro = [] (rosto padrão). Extremas (Guruguru/Awawa/＞＜/Gao) fora do automático. Gerado sozinho pelo status do Brain Link; `auto:false` = editado à mão (painel), preservado.
Expressão: UMA por vez. Plugin sai de toda expressão de emoção ativa (IsExpressionActive/ExitExpression; roupas No* intocadas) antes de entrar; nome exato; HOLD 0,8 s (`force` p/ autoteste). Causa da deformação antiga: empilhamento (ExitAllExpressions + Enter deixava várias ativas).
Warudo: Playground `FlyVTuberBridge.cs` (node id `flyvtuber.bridge.v2`, porta 18989). Recebe `apply` {emotion, candidates, gesture, gesture_expr, steer −1..1, wing, energy}. Expressão = 1º candidato existente. Movimento procedural em `Application.onBeforeRender`, eixos do corpo: cabeça (nod/shake/look/steer), peito (steer), UpperArm (wave/celebrate/point/shrug; asas → braços batendo).
Pipeline: `avatar/warudo.py` (instala, cena c/ backup, abre, handshake, autoteste), chamada pelo `FlyVTuber.exe` ao iniciar; troca de personagem: arrastar o .vrm no exe ou `FlyVTuber.exe personagem ARQ`.

## Live
Motor (`live/engine.py`): blocos de 100 ms, nunca mais rápido que o relógio. Uma ação por vez, vinda da fila.
Reflexos gravados (`live/reflexes.py`): cada estímulo inato × intensidade (0,6/1,0/1,5) gravado na cópia de treino (2 s + 0,6 s de cauda): comportamento, comando, grupos, regiões, amostra do mapa. Tocado na hora; trecho estável repetido se a ação for mais longa. Eventos regravados depois de cada treino/extinção. `config.live.reflexes=false` = sempre LIF ao vivo.
Cópia de treino: segunda FlyBrain (mesmo conectoma, W próprio). Treino/extinção/avaliação/gravação rodam nela; no fim `Trainer.copy_from` passa f (KC→MBON) + memória para a ao vivo.
Fila (`live/queue.py`): painel/demo/auto furam a fila; chat: cooldown por pessoa, limite por minuto, tamanho máximo, pausa, modo seguro (sem looming/amargo), aprovação (tudo ou só treinos).
Chat (`live/chat.py`): reward/bits/command/poll/raid → ação; `!palavra` → pista (filtro de tamanho e bloqueio); enquete → treino + apresentação. Twitch: IRC anônimo (justinfan, tags) para comandos, bits e raid.
Prioridade: processo em BELOW_NORMAL (+ afinidade opcional `live.cpu_cores`).

## Painel / atlas
`brain/atlas.py`: posição = média dos pontos de `coordinates` (µm); neurópilo dominante = mais sinapses entrada+saída; 78 neurópilos → 12 regiões (OL, VLNP, AL, MB, LH, SNP, INP, CX, LX, VMNP, PENP, GNG). Cache `data/cache/atlas.npz` (prepare). Painel desenha amostra ~25 mil (lobo óptico sub-amostrado ×0,35 + todos os neurônios do pipeline).
API (`web/server.py`): `/api/atlas` (uma vez), `/api/state` (~3 Hz: comportamento, comando, grupos, regiões, amostra base64 uint8, histórico, fila, job, Warudo, chat, legenda), `/api/stimulus`, `/api/event`, `/api/train[/extinguish|/forget|/evaluate]`, `/api/chat` (GET/POST), `/api/queue/*`, `/api/config`, `/api/avatar[/preview|/profile]`, `/api/presets[/save|/load|/delete]`, `/api/session[/save]`, `/api/demo/start|stop`. Overlay: `/overlay` (?mapa=0, ?fila=0, ?lado=direita, ?escala=1.2).

## Portas
Painel/overlay/API 8002 (`FLYVTUBER_PORT`) · Brain Link no Warudo 18989.
