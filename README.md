# RayCleaner 6.0

<div align="center">

<img src="logo.png" width="110" alt="Logo do RayCleaner">

> Uma ferramenta de limpeza de sistema leve, moderna e animada para Windows, desenvolvida em Python com Flet.

![Python](https://img.shields.io/badge/Python-3.12%2B-blue?style=for-the-badge&logo=python&logoColor=white)
![Flet](https://img.shields.io/badge/Flet-UI-purple?style=for-the-badge)
![Platform](https://img.shields.io/badge/Platform-Windows-lightgrey?style=for-the-badge&logo=windows&logoColor=white)

<img src="imagens/analise.png" width="230" alt="RayCleaner analisando o computador">
<img src="imagens/limpando.png" width="230" alt="Limpeza em andamento no tema azul">
<img src="imagens/concluido.png" width="230" alt="Limpeza concluída no tema vermelho">

</div>

---

## Sobre o Projeto

O **RayCleaner 6.0** é a maior evolução do projeto até agora. Ele analisa o computador antes de limpar, mostra quanto cada opção ocupa em um círculo colorido e deixa você escolher o que apagar. A interface foi refeita em **Flet**, com animações suaves, cinco temas e a logo no centro da tela, e o motor de limpeza foi reescrito para ser mais seguro.

---

## Novidades da Versão 6.0

- **Análise Antes da Limpeza:** O app mede quanto cada opção ocupa antes de apagar qualquer coisa.
- **Círculo Colorido:** Cada opção tem a sua cor, e o tamanho da fatia mostra quanto ela representa do total.
- **Discos do PC:** Mostra o espaço livre de cada disco e quanto o espaço ocupado diminuiu depois da limpeza.
- **Cinco Temas:** Preto, branco, azul escuro, vermelho escuro e roxo escuro. A escolha fica salva para a próxima abertura.
- **Novas Animações:** Lupa com zoom na logo durante a análise, partículas na limpeza e logo verde ao concluir.
- **Botão de Ajuda (?):** Explica o que cada opção apaga e o que continua no computador.
- **Novas Categorias:** Cache dos navegadores, miniaturas e relatórios de erro.
- **Reabrir como Administrador:** Um clique dentro do próprio app, sem precisar fechar e procurar o arquivo.

---

## Funcionalidades

- **Temporários do Usuário** (`%TEMP%`)
- **Temporários do Sistema** (`C:\Windows\Temp`)
- **Relatórios de Erro** de programas que travaram
- **Cache dos Navegadores** (Chrome, Edge, Brave e Firefox), sem apagar senhas, histórico ou logins
- **Miniaturas** de fotos e vídeos
- **Itens Recentes** do Windows
- **Arquivos de Prefetch** (`C:\Windows\Prefetch`)
- **Esvaziamento da Lixeira**
- **Seleção Rápida:** Marca ou desmarca todas as opções com um clique.
- **Detalhes da Limpeza:** Registro com o que foi apagado em cada opção.

---

## Segurança

- Arquivos temporários com **menos de 24 horas** são poupados, para não atrapalhar instalações em andamento.
- A **Lixeira** vem desmarcada e sempre pede confirmação.
- **Navegadores abertos** não são tocados; o app avisa para fechá-los antes.
- **Itens fixados** no Acesso Rápido e na barra de tarefas são preservados.
- Arquivos em uso são ignorados sem interromper o resto da limpeza.

---

## Aviso do Windows Defender / SmartScreen

Ao abrir o executável `.exe` baixado na aba **Releases**, o **Microsoft Defender SmartScreen** pode exibir um aviso dizendo que o Windows protegeu o computador.

- Isso ocorre porque o binário é distribuído de forma independente, sem certificado pago de assinatura digital (*Code Signing*) e sem histórico de downloads no Windows.
- O código-fonte completo do projeto está aberto neste repositório, permitindo que você inspecione exatamente o que é executado ou compile o app por conta própria.
- Caso confie na origem, clique em **Mais informações** e depois em **Executar assim mesmo**.

---

## Como Instalar e Executar

Você pode usar o aplicativo de duas formas: através do arquivo executável pronto ou pelo código-fonte.

### Opção 1: Executável Pronto (Recomendado)

1. Acesse a aba **Releases** no lado direito do repositório.
2. Baixe o arquivo `RayCleaner6.exe` da versão mais recente.
3. Caso apareça o aviso do SmartScreen, clique em **Mais informações** e em **Executar assim mesmo**.
4. Para limpar também os temporários do sistema e o Prefetch, clique em **Virar administrador** no topo da janela.

---

### Opção 2: Executar via Código-Fonte (Desenvolvimento)

Caso prefira rodar o projeto diretamente pelo Python:

1. Certifique-se de ter o **Python 3.12+** instalado em sua máquina.
2. Clone este repositório:
   ```bash
   git clone https://github.com/RayO-builder/RayCleaner_6.0.git
   cd RayCleaner_6.0
   ```
3. Instale as dependências necessárias:
   ```bash
   pip install -r requirements.txt
   ```
4. Execute a aplicação:
   ```bash
   python interface.py
   ```

Para rodar os testes, use `python -m unittest`. Para gerar o executável, instale o PyInstaller (`pip install pyinstaller`) e use `python -m PyInstaller RayCleaner6.spec`.

---

## Estrutura do Projeto

| Arquivo | Função |
|---|---|
| `interface.py` | Janela principal e andamento da limpeza |
| `medidor.py` | Círculo, logo, lupa e animações |
| `componentes.py` | Cartões, discos, ajuda e menu de temas |
| `temas.py` | Cores de cada tema |
| `limpador.py` | Motor de limpeza, discos e preferências |
| `test_limpador.py` | Testes automáticos do motor |

---

## Requisitos de Execução

- **Sistema Operacional:** Windows 10 ou 11.
- **Privilégios:** O aplicativo abre sem permissões especiais. Só os temporários do sistema (`C:\Windows\Temp`) e o `Prefetch` exigem **Administrador**.

---

## Contribuindo

Contribuições são sempre bem-vindas! Sinta-se à vontade para abrir uma *issue* ou enviar um *pull request* com melhorias, correções de bugs ou novas ideias.

---

## Autor

Desenvolvido por [RayO-builder](https://github.com/RayO-builder), com auxílio de IA.
