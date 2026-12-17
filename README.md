# MeshTerm V0.1

Cliente MeshCore em modo texto, inspirado nos terminais BBS e Minitel, sem
ambiente gráfico, pensado para Raspberry Pi, computadores antigos e CRT.
A ligação USB utiliza o protocolo binário do firmware Companion USB através
da biblioteca oficial meshcore_py (não é um terminal de texto AT).

## A primeira experiência não necessita de rádio

É necessário Python 3.10 ou superior. Extrair o ZIP e abrir um terminal
na pasta MeshTerm_V0.1.

Linux / Raspberry Pi (Debian, Raspberry Pi OS):
```sh
python3 meshterm.py --demo
```

Windows (PowerShell ou Windows Terminal):
```powershell
py -m pip install windows-curses
py meshterm.py --demo
```

A simulação não usa USB, Wi-Fi ou LoRa. Pode enviar mensagens fictícias,
navegar nos contactos e verificar os ACK simulados.

## Ligar um rádio real

1. Heltec V3 (ou outro rádio suportado), com firmware **Companion USB
   / Serial**, configurado para a rede MeshCore local. O firmware
   Companion BLE não deve ser assumido compatível com esta interface.
   Flasher: https://flasher.meshcore.io/
2. Antes de alterar o firmware, salvaguardar a identidade e configuração
   do nó por um método suportado pelo firmware. Não apagar a flash
   apenas para experimentar o terminal.
3. Ligar a antena adequada antes de alimentar o rádio. Usar cabo USB de
   dados e fechar qualquer outro cliente que esteja a usar o mesmo rádio.
4. Instalar as dependências. Usar de preferência um ambiente virtual.

### Windows

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe meshterm.py --ports
.\.venv\Scripts\python.exe meshterm.py --port COM3
```

Trocar COM3 pela porta real; se não indicar --port, surge uma selecção.

### Linux / Raspberry Pi

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python meshterm.py --ports
.venv/bin/python meshterm.py --port /dev/ttyUSB0
```

Em Raspberry Pi OS, instalar os pacotes python3 e python3-venv se não
estiverem disponíveis. A porta pode ser /dev/ttyACM0. Se o sistema der
"Permission denied", confirmar primeiro o grupo que possui a porta
(`ls -l /dev/ttyUSB0`); em Debian/Raspberry Pi OS geralmente é dialout.
Se necessário, `sudo usermod -aG dialout "$USER"` e terminar/reabrir
a sessão. Evitar correr o programa como root.

O valor predefinido é 115200 baud. É possível especificar outro com --baud.

## Teclado e interface

- 1 (ou F1): canais configurados no rádio, incluindo Public se disponível.
- 2 (ou F2): contactos guardados e conversas privadas.
- 3 (ou F3): informação local, bateria em volts e parâmetros RF.
- 4 (ou F4): ajuda.
- 5 (ou F5): ler novamente contactos/canais/estado ou reconectar.
- 6 (ou F6): alternar âmbar, verde e branco.
- 0 (ou F10): sair (confirmação S/N).
- Setas e ENTER: escolher canal ou contacto.
- Num diálogo: escrever, BACKSPACE, Ctrl-U (limpar), ENTER (enviar).
- PgUp/PgDn e setas cima/baixo em conversa: consultar histórico.
- ESC: voltar ao menu ou à lista.

Em contactos, apenas nós tipo Chat conhecidos e inequívocos permitem
enviar privadas. Outros tipos ficam em leitura. O utilizador continua
a poder ver a lista de repetidores e sensores. A identificação de
privadas usa o prefixo de chave do protocolo, não o nome visível.

Por desenho, as mensagens não são enviadas automaticamente, não se
publicitam dados de sensores e não se altera frequência, potência,
região, identidade, canais, chaves ou contactos do rádio.

A fila do Companion é consultada periodicamente. Em publicações, "Aceite
pelo radio" indica que o rádio aceitou o comando, não que os outros nós
receberam. Nas privadas, o ACK indica recepção confirmada; se expirar, não
há reenvio automático. Num erro de envio, o rascunho é preservado e não
há confirmação de entrega. O limite conservador é 140 bytes UTF-8,
não necessariamente 140 caracteres.

## CRT / modo texto

```sh
python3 meshterm.py --demo --columns 40 --theme green
python3 meshterm.py --demo --columns 80 --theme amber
python3 meshterm.py --demo --columns 40 --ascii
```

A aplicação precisa de pelo menos 40 x 20 células de terminal. Para
40 x 24 ou 80 x 25, ajustar o tamanho da janela/fonte ou o emulador.
O programa desenha dentro da largura seleccionada, não altera a
resolução de vídeo. A cor exacta depende da paleta do terminal e do CRT.

Isto é um cliente em Python para um anfitrião com terminal compatível
com curses; **não é directamente software Videotex nem um driver DIN
para Minitel físico**. Essa ligação pode ser desenvolvida depois,
mantendo o adaptador MeshCore.

## Validação V0.1

- Python 3.12 em Linux.
- Testes unitários da recepção, limites UTF-8, identificação de contactos,
  mudança de identidade e ACK/timeout.
- Teste de integração em pseudo-terminal Linux com a biblioteca real
  meshcore 2.3.25: handshake, leitura de configuração/contactos/canais,
  bateria, RX público/privado, TX público/privado, ACK.
- Interface exercitada automaticamente em terminal emulado 40x24 e 80x25:
  menu, abertura de canais, envio, contactos, privada, ACK e saída.
- Não houve ensaio RF com uma Heltec física nem execução em Windows.
- Sem arquivo em disco: últimas 200 mensagens por conversa na RAM.
- Não implementa ainda login em repetidores/rooms, importação de
  contactos, bloqueios, configurações avançadas, telemetria, BLE ou TCP.
- Não é recomendada a execução simultânea com outro cliente conectado
  ao rádio, pois a leitura da fila de mensagens é consumptiva.

Testes incluídos:
```sh
python -m unittest discover -s tests -v
```
O teste de integração PTY só se executa em Linux com a dependência instalada.
Teste de interface opcional (Linux): instalar pexpect e pyte, depois
`python tests/ui_smoke.py`.

## Próximas fases

1. V0.1: validar os portos série e comunicação numa Heltec física.
2. V0.2: arquivo local e melhores ecrãs de conversas, bloqueios.
3. V0.3: telemetria, descoberta e gestão de nós.
4. Variante Raspberry Pi ligada a TV CRT / terminal físico Minitel.

Referência API: https://github.com/meshcore-dev/meshcore_py
