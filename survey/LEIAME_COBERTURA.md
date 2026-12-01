# Cobertura Estimada

Programa para o seu computador: você põe a imagem (TIF) e o terreno
(LAS/LAZ) de cada área, a planilha das ERB/ERM e, se tiver, as capturas
do MeshMapper. O mapa de sinal aparece na hora, e você mexe ao vivo em
altura, potência, ganho, antena e WLAN de cada ERB/ERM.

Não precisa de internet nem de rádio: ele **não fala com equipamento
nenhum** (a biblioteca da Rajant nem vai no pacote).

## Instalar

1. Na máquina que tem Python, rode `build\gerar_exe_cobertura.bat` (pode
   ser com duplo clique). Sai a pasta `dist\CoberturaEstimada\`.
2. Dentro dela, duplo clique em **`instalar.bat`**. Ele copia o programa
   para `%LOCALAPPDATA%\Programs\CoberturaEstimada` e cria o atalho
   **Cobertura Estimada** na Área de Trabalho e no Menu Iniciar. Não pede
   administrador.
3. Para outro computador: copie a pasta `dist\CoberturaEstimada` inteira e
   rode o `instalar.bat` de lá. Não precisa de Python nele.

A janela é o **Microsoft Edge em modo aplicativo** (já vem no Windows),
sem barra de endereço, com um perfil só dele. Fechou a janela, fechou o
programa. Os seus dados — o `config.ini` e o cálculo guardado de cada
ERB/ERM — ficam em `%LOCALAPPDATA%\CoberturaEstimada` e sobrevivem a
reinstalar. `desinstalar.bat` remove o programa e pergunta antes de
apagar os dados.

Se ele não abrir: `CoberturaEstimada.exe --verificar resultado.txt`
confere tudo o que ele precisa e grava o resultado no arquivo. O erro de
partida também fica em `%LOCALAPPDATA%\CoberturaEstimada\cobertura_erro.txt`.

## Usar

**Arquivos → Adicionar arquivos.** Pode escolher tudo de uma vez; ele
separa sozinho:

| arquivo | o que é |
|---|---|
| `Cava Norte.tif` | a imagem da área; o nome do arquivo é o nome da área |
| `Cava Norte.las` / `.laz` | o terreno da mesma área (mesmo nome) |
| `areas.kmz` | polígonos das áreas, se preferir demarcar no Google Earth |
| `infraestrutura.csv` | a planilha das ERB/ERM (a mesma do site survey) |
| captura do MeshMapper (`.json`, `.kmz`, `.csv`) | medições, para calibrar |

**Calcular.** Da segunda vez em diante ele abre o último projeto sozinho,
e o cálculo de cada ERB/ERM vem do disco (fração de segundo).

Na tela:

- **Área** (em cima): uma área, ou *Todas as áreas* (clicar no nome de
  uma área no mapa abre ela).
- **2,4 GHz / 5,8 GHz**.
- **Lista de ERB/ERM** (esquerda): marque uma, várias ou todas. *Todas*
  respeita o filtro e a busca (filtro ERB + *Todas* = só as ERB). O número
  à direita é a parte da área em que aquela é a mais forte.
- **Cartões**: % da área acima do requisito, mediana, sem sinal; com as
  medições ligadas, o erro estimado × medido.
- **Mapa**: roda do mouse aproxima, arrastar move, `F` ajusta. Parado
  sobre um ponto: o sinal, quem serve e as três mais fortes com a
  distância, a cota e a posição.
- **Clique numa ERB/ERM** (no mapa ou na lista) abre o editor: ativa ou
  não, posição, altura da antena, perda no cabo, azimute e abertura
  (setorial), inclinação e, por banda, WLAN ligada, potência, ganho e
  abertura vertical. O mapa muda enquanto você mexe.
- **Nova ERB/ERM** (triângulo com +): clique no mapa onde ela ficaria. Ela
  nasce com a configuração mais comum das ERM da planilha (ou a da
  ERB/ERM aberta no editor).
- **Ajustes**: antena e ganho do veículo, requisito (a linha branca), raio
  de cálculo, fator k, zona livre do mastro, atenuação vertical máxima e
  a calibração com as medições.
- **Exportar**: a imagem da tela (PNG) e dois GeoTIFF (o mapa colorido e
  o sinal em dBm, para QGIS/ArcGIS); o relatório completo em PPT; e
  **Salvar planilha** com o que você mexeu — as colunas a mais da sua
  planilha (observação etc.) continuam lá.

## Como o sinal é calculado

Para cada ERB/ERM, uma vez, ao longo de raios a partir da antena:

- **Espaço livre** com a distância em 3D.
- **Difração** pelo relevo (gume de faca, ITU-R P.526), com **duas
  cristas por Deygout**: o horizonte da antena e o horizonte visto do topo
  dele. A de maior ν é a principal; a outra é medida em relação a ela.
- **Curvatura da Terra** com k = 4/3.
- **Superfície × chão**: os obstáculos são a superfície do LAS (inclui
  vegetação, prédios, pilhas); a antena do veículo fica a 4 m do **chão**
  (pontos de classe 2). Em volta do mastro (6 m), a superfície é a própria
  torre ou o contêiner e não barra a antena.

Isso fica guardado. Depois, por cima, sem refazer o relevo:

- **Diagrama vertical**: 12·(desvio/abertura)², até 20 dB (3GPP TR 36.814).
- **Setor**: o mesmo no plano horizontal, se tiver azimute e abertura.
- **Potência + ganho da ERB/ERM + ganho do veículo − cabo**: uma soma.
- **Calibração**: com 20 leituras ou mais por banda, a mediana de
  (medido − estimado) corrige a banda; correção acima de 15 dB é rejeitada
  e o relatório diz (é posição, altura ou potência errada, não antena).

Por isso: mudar potência, ganho ou cabo é instantâneo; mudar diagrama é
~0,1 s por ERB/ERM; mudar posição ou altura refaz só aquela (~1 s).

## Conferência do cálculo

Os testes (`teste_survey.py`, turmas `TestConferenciaDoCalculo` e
`TestProjetoCobertura`) conferem cada parte contra a conta à mão:

| o quê | contra | resultado |
|---|---|---|
| espaço livre | fórmula de livro (1 km em 2437 MHz = 100,19 dB) | até 0,02 dB |
| difração J(ν) | integral de Fresnel exata | até 0,2 dB |
| uma crista | ν calculado à mão | 0,05 dB |
| duas cristas (as duas ordens) | Deygout de livro | 0,3 dB |
| curvatura da Terra | bojo de 2,12 m a 6 km | 0,05 dB |
| zona livre do mastro, chão × copa, setor, meia abertura = 3 dB | conta à mão | exato |
| sombra ao norte do muro aparece ao norte na imagem | posição no terreno | ok |
| potência +3 dB | o mapa inteiro sobe 3 dB | exato |
| calibração | desvio conhecido de +5 dB | 5,0 ± 0,6 |

E o cálculo rápido contra um cálculo independente ponto a ponto pelo
perfil reto, numa cava sintética com bancadas:

- em visada, igual ao espaço livre (90% dos pontos a menos de 0,25 dB);
- atrás das cristas, a amostragem em raios fica a 0,2–0,4 dB do perfil
  reto na mediana (90% a menos de 2–3,3 dB);
- o método é igual ao Deygout de livro na mediana e fica entre as duas
  referências da ITU-R P.526 (Deygout, que tende a exagerar a perda, e
  Bullington, que tende a subestimar) em 72–93% dos pontos.

**O que o modelo não faz** — vale saber ao ler o mapa:

- Vegetação conta como obstáculo cheio (o lado conservador): atrás de uma
  mata o mapa mostra menos sinal do que o real.
- Até duas cristas por caminho. Onde passa por muitas bancadas, a perda
  real tende a ser maior que a estimada.
- Perda acima de 167 dB é guardada como 167 (cerca de −130 dBm, bem abaixo
  do que o mapa pinta).
- Reflexão nas paredes da cava não entra.

A calibração com o MeshMapper é o que amarra o estimado ao real. Sem
medições, o estimado é o modelo puro.
