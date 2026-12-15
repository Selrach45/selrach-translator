# Selrach Translator

Tradutor para Windows feito para quem joga com gente de fora e joga coisa em japonês. São três frentes:

- **Visual novel**: traduz o roteiro inteiro de uma vez com o Gemini adaptando as falas (não é tradução literal) e instala como um patch no jogo. Para engines que o patch ainda não cobre, tem o modo ao vivo, que lê o texto direto do jogo com o LunaHook.
- **Jogos pela tela**: para qualquer jogo, inclusive online. Aperte F9 e a tradução aparece em cima de cada botão do menu; o clique passa direto para o jogo. Cada texto é traduzido uma vez só e fica num dicionário do jogo, então com o tempo quase não gasta API. F10 manda a tela inteira para a IA.
- **Call no Discord**: o que o seu amigo fala (inglês, japonês ou tailandês) aparece em português na hora, e você fala em português segurando uma tecla e ele ouve a tradução com a sua própria voz.

Também tem uma aba de texto e os atalhos F6/F7, que traduzem o que estiver copiado em qualquer janela.

## Requisitos

- Windows 10 (versão 2004 ou mais nova) ou Windows 11
- Uma chave grátis do Gemini ([AI Studio](https://aistudio.google.com/apikey))
- Placa de vídeo NVIDIA recomendada. Sem ela funciona, mas a voz e a leitura de tela ficam bem mais lentas
- Uns 10 GB livres (PyTorch, Whisper e a voz clonada)
- Para a call: o [VB-CABLE](https://vb-audio.com/Cable/), que vira o microfone do Discord

## Instalação

1. Baixe o projeto (Code > Download ZIP) e extraia numa pasta sem acento no caminho, de preferência.
2. Rode o `instalar.bat`. Ele procura o Python 3.11 (e oferece instalar se não tiver), cria o ambiente na própria pasta, instala o PyTorch certo para a sua placa e as bibliotecas, e pergunta se você quer:
   - a voz clonada (XTTS). No Windows ela precisa do Microsoft C++ Build Tools, e o instalador oferece instalar;
   - o LunaHook, baixado do GitHub oficial do LunaTranslator;
   - um atalho na área de trabalho.
3. Abra pelo atalho ou pelo `iniciar.bat`, vá em **Configurações** e cole a chave do Gemini.

A página **Início** mostra o que ainda falta configurar.

## Como usar

### Visual novel (patch)

Escolha a pasta do jogo e siga os botões na ordem: extrair o roteiro, sugerir os nomes dos personagens (confira o glossário), traduzir e aplicar. A tradução continua de onde parou, e com a opção de esperar a cota marcada ela segue sozinha quando a cota grátis volta. Antes de aplicar, o botão **Revisar** procura falas que ainda estão em japonês, que ficaram com o nome do personagem grudado ou que são longas demais para a caixa de texto.

O patch é um arquivo separado (`jogo.pfs.001` e afins): os arquivos originais não são tocados, e remover o patch volta o jogo ao japonês. Por enquanto só a engine Artemis é suportada.

Também dá para fazer tudo pela linha de comando:

```
.venv\Scripts\python -m vn_patch extrair "C:\caminho\do\jogo"
.venv\Scripts\python -m vn_patch traduzir "C:\caminho\do\jogo" --continuar
.venv\Scripts\python -m vn_patch aplicar "C:\caminho\do\jogo"
```

### Jogos (tela)

Clique em **Iniciar tradução**, volte para o jogo e aperte F9 nos menus. Deixe o jogo em janela ou em tela cheia sem borda (a tela cheia exclusiva fica por cima da tradução). O dicionário de cada jogo pode ser revisado, exportado e importado em JSON, CSV ou TSV.

Esse modo só lê a tela, não mexe nos arquivos nem no processo do jogo.

### Voz

1. Instale o VB-CABLE e, no Discord, escolha **CABLE Output** como microfone.
2. Na página **Voz**, escolha o idioma do amigo (ou automático), o seu microfone e **CABLE Input** como saída.
3. Grave uns 20 segundos da sua voz para a voz clonada.
4. Clique em **Iniciar tradução da call**. O amigo é traduzido sozinho; para falar, segure a tecla (Alt por padrão).

## Cota do Gemini

O plano grátis tem uma cota diária por modelo. O app usa vários modelos em sequência e, quando todos acabam, cai para o Google Tradutor. A cota volta à meia-noite no horário do Pacífico (5h ou 4h em Brasília, dependendo da época do ano). A página **Configurações** mostra a situação de cada modelo.

Trechos que o filtro do Gemini recusa ficam no original.

## Problemas comuns

- **O app fecha ou não abre**: veja `data\erros.log`.
- **A tradução por cima do jogo não aparece**: troque o jogo para janela ou tela cheia sem borda.
- **O amigo não ouve a sua voz**: confira se a saída do app é o CABLE Input e o microfone do Discord é o CABLE Output.
- **F9/F10 não funcionam dentro do jogo**: alguns jogos rodando como administrador bloqueiam as teclas; abra o app como administrador também.

## Créditos e licenças

- [LunaHook / LunaTranslator](https://github.com/HIllya51/LunaTranslator) (GPL-3.0): leitura de texto das visual novels no modo ao vivo. Os binários não vêm neste repositório; o instalador baixa da página oficial.
- [Whisper](https://github.com/openai/whisper) (MIT): reconhecimento de voz.
- [XTTS v2 / Coqui TTS](https://github.com/coqui-ai/TTS): voz clonada. O modelo usa a Coqui Public Model License, que **não permite uso comercial**.
- [EasyOCR](https://github.com/JaidedAI/EasyOCR) (Apache-2.0): leitura de texto da tela.
- Formato `.pfs` da Artemis documentado a partir do [GARbro](https://github.com/morkt/GARbro).
