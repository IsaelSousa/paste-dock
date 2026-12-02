<img src="assets/icon.svg" width="64" height="64" alt="">

# paste-dock

Dock lateral para guardar senhas localmente e digitá-las em outros aplicativos.

1. Clique no botão circular da borda para mostrar os ícones. Abra o **Cofre** pelo cadeado e crie uma senha mestra de pelo menos 12 caracteres.
2. Adicione uma entrada com apelido e senha. Clique no apelido e foque o campo de destino durante a contagem.
3. Arraste o botão circular para mover o dock no Windows ou no X11. A posição é salva. Em **Ajustes**, você pode voltar para uma borda, escolher um atraso de 1 a 15 segundos e ativar **Sempre no topo**.

**Fechar o cofre ao selecionar uma senha** vem ativado nos Ajustes. A tela do cofre se recolhe e a digitação continua agendada. Clique no cadeado para reabrir a tela e acessar **Cancelar digitação**.

**Notas rápidas** salva automaticamente um bloco de texto local, em um arquivo separado do cofre criptografado.

**Área de transferência** mantém até 20 textos e imagens recentes em memória quando você ativa o histórico. Selecione um item para ver a prévia e clique em **Copiar item** para reutilizá-lo. **Pausar histórico** impede novas capturas e **Limpar** apaga a lista. O histórico é descartado quando o app fecha. No Linux, a captura depende de o ambiente gráfico disponibilizar o conteúdo ao aplicativo.

No Windows e no X11, um processo separado lê o conteúdo copiado. Se o aplicativo de origem demorar mais de três segundos para responder, a leitura é descartada.

Quando a bandeja do sistema está disponível, o Paste Dock usa um ícone na área de notificação. Pelo menu do ícone é possível mostrar ou ocultar o dock e sair do aplicativo. No Linux, o app usa uma janela normal se o ambiente gráfico estiver sem bandeja.

Em **Ajustes**, altere ou desative os atalhos de teclado. Os padrões são **Ctrl+Shift+F7** para mostrar o dock, **F8** com os mesmos modificadores para o Cofre, **F9** para Notas rápidas e **F10** para Área de transferência. Os atalhos funcionam globalmente no Windows e no Linux X11. No Wayland, funcionam quando o Paste Dock está em foco.

O **Autoclicker** oferece cliques simples, duplos e triplos com os botões esquerdo, direito ou do meio. Pode seguir o cursor ou clicar em um ponto salvo, com atraso inicial, intervalo, variação opcional e repetição limitada ou contínua. Use **Ctrl+Shift+F11** para iniciar ou parar, ou personalize o atalho em **Ajustes**. No Windows e no Linux X11, os dois modos de posição estão disponíveis. No Wayland, **Seguir cursor** usa `/dev/uinput`. Para **Ponto fixo**, clique em **Escolher ponto** e marque o local na tela. Ao iniciar, autorize o controle do ponteiro e selecione o mesmo monitor na janela do sistema.

O ponto vermelho no botão principal indica que o autoclicker está ativo. Clique nele com o botão direito ou clique no ícone de parada do dock para interromper. As opções de botão, tipo de clique, atraso, repetição e variação ficam em **Avançado**.

O app começa com atraso de 3 segundos. O botão **Cancelar digitação** interrompe a operação a qualquer momento. A digitação também para se a janela de destino mudar durante o envio. Em navegadores, campos diferentes podem compartilhar a mesma janela nativa. Mantenha o campo desejado em foco até concluir.

O cofre é criptografado com AES-GCM e a chave é derivada da senha mestra com scrypt. Quando desbloqueado, use **Bloquear após** para definir de 1 a 1.440 minutos sem interação com o painel. O padrão é 5 minutos. O botão do cadeado bloqueia imediatamente. As senhas são digitadas sem passar pela área de transferência. Guarde a senha mestra, pois ela é necessária para recuperar o conteúdo do cofre.

## Compatibilidade

| Ambiente | Cofre | Ancoragem lateral e Sempre no topo | Digitação |
| --- | --- | --- | --- |
| Windows | Sim | Sim | Sim, em aplicativos que aceitam entrada simulada |
| Linux X11 | Sim | Depende do gerenciador de janelas | Sim, com XTEST e `libxdo.so.3` |
| Linux Wayland | Sim | Indisponível | Indisponível |

No Debian e Ubuntu, instale `libxdo3` e as bibliotecas gráficas do Qt necessárias, incluindo `libxcb-cursor0` para X11. Use uma sessão X11 para habilitar a digitação e a fixação no Linux.

## Executar a partir do código

Com Python 3.10 ou superior, rode no Windows:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python app.py
```

No Linux:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

## Gerar pacote portátil

No sistema de destino, use o Python do ambiente virtual para instalar `pyinstaller` e executar `package.py`. O pacote sai em `dist/` como ZIP no Windows e como `.tar.gz` no Linux. Extraia o arquivo inteiro e execute `PasteDock.exe` ou `PasteDock` dentro da pasta extraída. No Linux, o pacote usa as bibliotecas gráficas do sistema e deve ser gerado em uma distribuição com glibc igual ou anterior à do destino. No Debian, a compilação também requer a biblioteca compartilhada da versão de Python usada, como `libpython3.13`.

Para gerar o instalador do Windows, execute `makensis installer.nsi` depois de construir o pacote do Windows. Ele cria `dist/PasteDock-Setup.exe` e instala o app apenas para o usuário atual. A desinstalação preserva o cofre.
