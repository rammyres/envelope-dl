# Envelope DL

Webapp (Flask + reportlab) que gera PDF em tamanho real: envelope DL (220 × 110 mm) com
remetente, chancela dos Correios (Carta, SEDEX, SEDEX 10, PAC), verso e AR (PDF separado).

## Privacidade

O servidor é **sem estado**. Remetente, contrato e UF/DR ficam no `localStorage` do navegador
do usuário e são enviados apenas no momento de gerar o PDF; o servidor usa na memória,
não grava nada em disco e não registra requisições (sem access log, `Cache-Control: no-store`).
Na primeira visita (ou se faltar algum dado) abre um modal para preencher.
Em Configurações há exportar/importar (.json) para levar os dados a outro computador.

## Docker Compose

    docker compose up -d --build
    # http://127.0.0.1:5888

- Porta/endereço: copie `.env.example` para `.env` (`PORT`, `BIND`). Por padrão só `127.0.0.1`.
  Para a rede local, `BIND=0.0.0.0` — use HTTPS atrás de um proxy se expuser fora da rede.
- Fontes BB (opcional): coloque `regular.ttf` e `bold.ttf` em `./fonts/` e rode
  `docker compose restart`. Sem elas usa Carlito.
- Contêiner não-root, sistema de arquivos somente leitura, sem capabilities.

## Sem Docker

    pip install -r requirements.txt
    python app.py        # http://127.0.0.1:5888

## Impressão

Imprima a 100% / "tamanho real". Teste em papel comum com "Desenhar contorno do envelope" e
ajuste X/Y até alinhar com o logo pré-impresso.
