# FlyVTuber

O cérebro de uma mosca de verdade dirige o seu VTuber. É o conectoma FlyWire 783, com
134 181 neurônios e o modelo LIF de Shiu et al. 2024. Comer, fugir, se limpar, gostar e
evitar viram expressão e movimento em **qualquer personagem VRM** no Warudo. O chat da live
alimenta, assusta e ensina a mosca, e ela lembra o que aprendeu entre uma live e outra.

## Começar: dois cliques

1. Baixe o **`FlyVTuber-windows.zip`** na página de
   [Releases](../../releases/latest), descompacte numa pasta e abra **`FlyVTuber.exe`**.
   (Clonou o repositório? Compile o exe com `sh launcher/build.sh`, ele precisa de Go 1.22.)
2. Na primeira vez ele prepara tudo sozinho (5 a 10 min): cria o ambiente Python, instala as
   dependências e baixa os dados do FlyWire (58 MB).
3. O painel abre no navegador em http://127.0.0.1:8002/.

Você precisa de Windows 10/11, do [Python 3.11+](https://www.python.org/downloads/)
(marque *Add python.exe to PATH*) e do Warudo (Steam). Sem o Warudo, o painel e o overlay
funcionam do mesmo jeito.

Ao abrir, o FlyVTuber confere e configura o Warudo sozinho. Ele instala o script
**Brain Link**, põe o node na cena (com backup), abre o Warudo e lê o personagem. Se a cena
precisar mudar com o Warudo aberto, ele pergunta antes de reiniciar.

## Gravar um vídeo

- Clique em **▶ Demonstração** no painel, ou abra `FlyVTuber.exe demo`. É um roteiro de cerca
  de 2 minutos: açúcar, limão, susto pela esquerda e pela direita, carinho na antena, a
  enquete que ensina a mosca a gostar de `!pizza` e o teste mostrando que ela lembrou.
  O chat é simulado e cada passo aparece com legenda.
- No OBS, adicione **Fonte → Navegador** com `http://127.0.0.1:8002/overlay` (1920×1080,
  fundo transparente). O overlay mostra o cérebro acendendo, como a mosca está, quem
  interagiu, a fila e as legendas da demo.
  Opções: `?lado=direita`, `?mapa=0`, `?fila=0`, `?escala=1.2`.

## Na live

**Chat da Twitch direto.** Na aba **Live**, digite o canal e clique em *Ler chat*. Não
precisa de login. Comandos que funcionam no chat:

| Comando | O que acontece na mosca |
|---|---|
| `!acucar` | açúcar: ela come, feliz |
| `!limao` | amargo: ela rejeita |
| `!susto` | ameaça: ela foge (o lado alterna) |
| `!carinho` | toque na antena: ela se limpa |
| `!qualquercoisa` | vira um "cheiro"; se ela aprendeu, gosta ou evita |
| bits | susto mais forte quanto maior o valor |

**Pontos do canal, YouTube e Kick (Streamer.bot).** Use a sub-ação *Fetch URL* com os
endereços prontos da aba Live (botão *Copiar*):

| Evento | Endereço |
|---|---|
| Pontos do canal | `/api/chat?user=%user%&type=reward&name=%rewardName%` |
| Bits / Super Chat | `/api/chat?user=%user%&type=bits&amount=%bits%` |
| Comando | `/api/chat?user=%user%&type=command&text=%rawInput%` |
| Enquete que treina | `/api/chat?type=poll&name=!brocolis&choice=gostar` |
| Raid | `/api/chat?user=%user%&type=raid` |

Os nomes de recompensa que o FlyVTuber entende são *Dar açúcar*, *Limão no açúcar*, *Susto*
e *Carinho*. Dá para trocar em `state/config.json`.

**Para a live não travar:**
- Tudo passa por uma fila com espera por pessoa e um limite de ações por minuto.
- O *modo seguro* bloqueia sustos e amargo.
- *Pausar interações* fecha a entrada do chat; *aprovar* faz cada pedido esperar o seu ok.
- Os **reflexos gravados** fazem a mosca reagir em menos de 1 s. É a resposta real do cérebro,
  gravada uma vez em segundo plano (cerca de 5 min na primeira vez). O overlay mostra
  "reflexo gravado".
- Treinos rodam numa **segunda cópia do cérebro**, então o avatar nunca congela.
- O cérebro roda com prioridade baixa, para o OBS e o Warudo terem a CPU primeiro.

No fim da live, o resumo (quem mais interagiu, o que ela aprendeu, como passou o tempo) fica
em `logs/sessoes/`.

## Treinar a mosca

Na aba **Treino**: escreva um evento (`!pizza`), escolha *Gostar* ou *Evitar*, o número de
ensaios e a intensidade da dopamina, e clique em *Treinar*. A curva aparece ensaio a ensaio.

- *Extinguir* enfraquece a memória: a pista é apresentada sem recompensa.
- *Esquecer* apaga a memória daquele evento.
- *Avaliar* mede o acerto comparado ao acaso.

Só o corpo cogumelo aprende (sinapses KC→MBON, dopamina); o resto do conectoma é a mosca,
fixa. Ela aprende a **gostar ou evitar**, não truques.

**Personalidades:** na aba Live, *Salvar a atual* guarda a memória, o mapa de expressões e as
regras do chat com um nome. *Carregar* troca de "mosca" na hora.

## Personagem

- **Trocar:** arraste o `.vrm` (ou `.warudo`) em cima do `FlyVTuber.exe`.
- **Calibrar:** na aba **Personagem**, escolha qual expressão do modelo vale para cada emoção.
  O botão *Ver* mostra no Warudo. "Rosto padrão" quer dizer nenhuma expressão.
- Só uma expressão fica ativa por vez, sem empilhar; o neutro é o rosto padrão.

## Comandos

`FlyVTuber.exe` sem argumentos liga tudo. Também aceita:

| Comando | O que faz |
|---|---|
| `demo` | liga tudo e já começa a demonstração |
| `setup` | confere dados e Warudo (autoteste das expressões) e roda os testes rápidos |
| `warudo [--reiniciar]` | só a configuração do Warudo |
| `personagem ARQUIVO.vrm` | troca o personagem |
| `testes [completo]` | testes automatizados (completo: conectoma inteiro, alguns minutos) |
| `bench` | quanto de CPU o cérebro usa por segundo de mosca |
| `galeria [--emocoes]` | foto de cada expressão no Warudo (`logs/expressoes/`) |
| `personagens [--warudo]` | baixa 5 VRM livres e testa o cérebro em cada um |

## Pastas

```
FlyVTuber.exe        dois cliques
flyvtuber/           o programa (um pacote Python só)
  brain/             conectoma, LIF, grupos de neurônios, aprendizado, atlas 3D
  avatar/            perfil de expressões, Brain Link e configuração do Warudo, leitura de VRM
  live/              motor em tempo real, fila, reflexos gravados, chat, sessão, presets, demo
  web/               painel e overlay (servidor embutido)
tests/               testes automatizados
launcher/            código do FlyVTuber.exe (Go) e ícone
docs/SPEC.md         detalhes técnicos e científicos
state/               o que é seu: memória da mosca, perfis, presets, config (criado ao usar)
data/  logs/         baixado/gerado: dados FlyWire, caches, relatórios (pode apagar; volta sozinho)
```

## Ciência e créditos

- Conectoma: **FlyWire Consortium**, FlyWire 783, CC BY 4.0,
  [doi:10.5281/zenodo.10676866](https://zenodo.org/records/10676866).
- Modelo LIF do cérebro inteiro: Shiu et al., *Nature* 2024.
- É uma **simulação** do cérebro de uma mosca a partir do conectoma real; não é uma mosca
  sentindo. Alguns neurônios de saída (limpeza, orientação) foram escolhidos pelos dados da
  própria simulação; detalhes em `docs/SPEC.md`.

## Problemas comuns

| Sintoma | O que fazer |
|---|---|
| "Não achei o Python" | instale o Python 3.11+ marcando *Add to PATH* e abra de novo |
| Warudo "reinicie o Warudo" | feche o Warudo e abra o FlyVTuber, ou rode `FlyVTuber.exe warudo --reiniciar` |
| Porta 8002 em uso | o FlyVTuber já está aberto em outra janela |
| Rosto estranho | aba Personagem: troque a expressão daquela emoção, ou use "rosto padrão" |
| Qualquer erro | veja `logs/flyvtuber.log` e `logs/warudo.json` |
