# MeshTerm — orientações de desenvolvimento

O utilizador prefere discutir a arquitectura e fazer ensaios reais na bancada,
mantendo a estabilidade de cada versão.

- Base V0.2: Python 3.10+, curses, firmware MeshCore Companion USB,
  meshcore 2.3.25, 115200 baud.
- Preservar modo --demo sem dependência da biblioteca MeshCore; não emite RF.
- Preservar navegação estilo BBS/Minitel, larguras 40 e 80 colunas,
  português de Portugal e funcionamento apenas por teclado.
- Não mudar definições RF, chaves, identidade, contactos ou canais do
  rádio sem pedido explícito. Nunca enviar mensagens automaticamente.
- Usar ACK real como confirmação de privada; aceitação do comando
  de canal não é confirmação de entrega.
- Serializar os comandos, incluindo a leitura da fila, para evitar
  corridas na porta série. Tratar desconexões e erros.
- Sanitizar texto recebido; não executar sequências de controlo remotas.
- Manter testes existentes; para mudanças executar:
  python -m unittest discover -s tests -v
- Testar modo demo em 40x24 e 80x25. A V0.1 foi validada pelo utilizador em Heltec V3/COM8 e T-Deck. A prova de integração PTY não substitui
  um ensaio com hardware real. Declarar o que foi ou não verificado.
- Documentar mudanças e incrementar a versão sem quebrar uma versão
  que já tenha sido validada na bancada.

- V0.2: criação/adesão hashtag, privada e link, adição de Companion por
  chave pública/link. Preservar a leitura de todos os slots e a validação
  de posição vazia antes de escrever. Nunca sobrepor slot 0, contactos
  existentes ou canais ocupados. Chaves privadas nunca devem ser
  gravadas em ficheiros, logs ou enviadas em mensagens.
- Usar o firmware reportado (max_channels), não um limite fixo.
