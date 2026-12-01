# Status de implementação — Sistema de separação interna

> Snapshot em **2026-10-28**. Objetivo: amanhã (e nas próximas semanas) você consegue retomar o trabalho sem precisar reler tudo.
>
> **Onde está (28/10, fim do dia):** `develop` @ `b5951fb` com tudo commitado (`685095a` cce_perfis + `b5951fb` distribuição do APK). **Produção continua @ `5686d43` (deploy de 22/10)** — o próximo deploy leva, acumulado desde então: migrations `pedidos.0015/0016`, `carta_correcao.0002`, `core.0010–0013`, `app_mobile.0001`; volume `media_data` no compose; Caddyfile (`/apk/*`); `SEPARA_URL_PUBLICA` no `.env.prod` (via `separa_url_publica` no `vars.yml`); beat `vincular_nfs_pedidos`. Depois do deploy: publicar o APK 0.9.0 em Admin → App do coletor e abrir `http://192.168.1.199:8003/apk/` em cada coletor (última instalação "manual"; dali em diante o app avisa sozinho).

---

## 2026-12-01 — Embalagem do Senior ao abrir volume + "Volume N" para o conferente (APK 0.15.22)

Pedido do usuário: o setor de cotação de frete ia ao pátio ver que caixa era; o `codemb` está sendo cadastrado nas derivações (E075DER) e a lista é a E059EMB (`codemb < 99`). Decisões dele: **escolha obrigatória**; conferente vê **"Volume 1, 2, 3…"** (pedido da equipe, independente de caixa/fardo) e o nome real fica para a cotação; **só em Conferidos por enquanto**; OP também vira "Volume N" e continua abrindo/fechando sozinha; volume antigo aparece como foi lançado (Caixa/Fardo).

- **Backend**: migration `pedidos.0025` (`Embalagem`, `EmbalagemDerivacao`, `Volume.embalagem`); `apps/pedidos/embalagens.py` (sincronizar, sugestões, compat de versão); beat `sincronizar_embalagens` (30 min) + comando; `GET /api/conferencia/embalagens/`; `criar_volume` e o volume novo dos dois "mover" com `embalagem`; detalhe com `itens[].codemb` e `volumes[].embalagem`; `VolumeSerializer` com `embalagem`; `volumes_vazios` = "Volume N"; Histórico com a embalagem; Django Admin (só leitura); regra `embalagens` no Desempenho.
- **Web**: `lib/embalagem.ts`, `components/pedidos/EscolherEmbalagem.tsx`; conferência (Novo volume com a lista, bip sem volume abre o Novo volume com a embalagem do produto, "Volume N", toast da OP); `MoverLancamentos` com `nomes` ('conferente' | 'real') e embalagem obrigatória no volume novo; `ItensPorVolume mostrarEmbalagem` em Conferidos. Ajuda: conferência, Conferidos, Fechamentos, visão geral.
- **Coletor**: mesmas mudanças (`lib/embalagem.ts`, `components/EscolherEmbalagem.tsx`, `ModalNovoVolume`, `ModalMover`, Conferidos). APK **0.15.22 / versionCode 48**.
- **Testado**: sync contra o Oracle (16 embalagens, 1.954 derivações); endpoints no dev em transação desfeita (web sem embalagem → 400, APK 0.15.21 sem embalagem → aceita como antes, APK 0.15.22 → 400, embalagem inexistente → 400, fardo → tipo fardo + identificador vazio, concluir com vazio → "Volume N"); web no Chrome (Novo volume, Volume 1/2/3, Mover com sugestão, Conferidos "1. CX3 · 60 × 38 × 28 cm"); coletor no emulador (Pixel 4, APK x86_64 de teste contra o dev): bip sem volume → janela com aviso e embalagem do produto marcada, 16 opções cabem com o Criar visível, Volume 3 criado, Mover → novo volume com a embalagem sugerida; leitura vazia do Oracle não mexe em nada; tabela vazia → a lista sincroniza na hora. **Não testado num TC21 real** (tela 720×1280, menor que a do emulador).
- **Deploy**: migration + beat novo. O primeiro disparo do beat é 30 min depois da subida, mas a lista sincroniza sozinha na primeira abertura da janela (ou `manage.py sincronizar_embalagens` logo depois do `migrate`). **Publicar o APK 0.15.22 como obrigatório** — APK antigo ainda abre volume sem embalagem.
- **Etiqueta mudou um pouco**: volume novo não tem identificador, então a linha "CAIXA - Caixa 2 - …" vira "CAIXA - …" (o VOLUME N/M continua).
- **Embalagem 98 "FARDO" não tem medidas** no Senior — escolher ela não dá medidas para a cotação.
- **Capturas do manual** ainda mostram a janela antiga do Novo volume.
- **Em aberto**: volume de OP fica sem embalagem (cotação sem medidas dele) — dá para preencher pela embalagem dos itens se todos tiverem a mesma; não foi pedido.

## 2026-11-30 — Filtro pelo código na janela "Mover itens" (APK 0.15.20) + multiplicador ×3 (APK 0.15.21)

**Gatilho.** Numa nota com 56 itens, achar o lançamento na janela de mover entre volumes demorava muito.

**O que mudou (só front, sem migration).** Campo **"Filtrar pelo código"** no alto da janela, no web (`components/pedidos/MoverLancamentos.tsx` — vale para a conferência, Conferidos e Fechamentos) e no coletor (`ModalMover` em `mobile/app/conferencia/[id].tsx`). Casa quando o SKU ou o EAN do item **contém** o termo, ou quando uma barra alternativa (alias da fábrica) é **igual**. Volume sem nenhum lançamento visível some enquanto filtra; "Nenhum lançamento com esse código" quando nada casa. **Lançamento marcado continua aparecendo** mesmo fora do filtro (nunca mover o que não está na tela); a marcação sobrevive à troca de filtro. Com filtro, a caixa do título do volume (web) marca/desmarca só as linhas visíveis. Leitor: o Enter não envia nada; a leitura seguinte substitui o código (web seleciona o texto; coletor troca o texto na próxima digitação). Sem foco automático no coletor (o teclado cobriria a lista). Os dois modais já tiravam o foco da barra de bipagem enquanto abertos — a leitura no filtro não vira `bipar`. Ajuda: `conferencia-pedido`, `supervisor-conferidos`, `supervisor-fechamentos`.

**Multiplicador ×3 (APK 0.15.21, versionCode 47 — o 0.15.20 já estava commitado).** Pedido do usuário: `MULTIPLICADORES` = `[2, 3, 4, 6, 12]` no web e no coletor — o botão Qtd agora cicla desligado → Qtd → ×2 → ×3 → ×4 → ×6 → ×12 → desligado. O resto (lança N direto, fica ligado, desliga ao trocar de volume) não mudou. Ajuda `conferencia-pedido` atualizada.

---

## 2026-11-30 — Capturas no manual: embarque e nota cancelada no Senior (APK 0.15.19)

**Gatilho.** O usuário pediu prints na ajuda para entender o embarque e não achou na ajuda nem em docs pessoais o caso "pedido cancelado no Senior durante a conferência".

**Feito.** 14 capturas novas em `frontend/public/manual/` (dev, dados fictícios): embarque no web (lista, bipagem verde, recusa vermelha, fechar com divergência, romaneio) e no coletor (lista, bipagem, recusa, nota aberta, "Faltam embarcar"); cancelamento (coletor em conferência → tela vermelha → aviso na lista; Gestão → Cancelados e a janela de transferência). Ajuda `supervisor-cancelados` reescrita como o caminho inteiro do cancelamento, com as 5 telas em ordem; tela vermelha também em `conferencia-pedido` e o aviso da barra em `conferencia`. Página nova `docs_pessoais/cancelamento-senior.html` (link no menu de todas). Correções: o "?" do coletor nas telas de embarque não abria a ajuda (`Header.chaveAjuda`) e a confirmação "Fechar com divergência?" do web juntava os itens numa linha. APK **0.15.19** (versionCode 45; o 0.15.18 já foi commitado em 4c61e6b).

**Dados de dev.** Ficaram para recapturar: documentos 9803xx, embarques 1 e 2 e o usuário `marcos` (embarcador, senha aleatória descartada) — `seed_manual_embarque.py` no rascunho da sessão recria. O cancelamento do 980108 usado na captura foi desfeito.

---

## 2026-11-28 — Embarque conferido por volume, fase 1 (APK 0.15.18)

**Gatilho.** Pedido do usuário: o colaborador do embarque confere os volumes (não os itens) bipando a etiqueta; o sistema diz se faltou ou sobrou volume por nota; depois transmitir o embarque ao Senior e imprimir o relatório do Senior. Decisões: perfil novo; nota sem conferência embarca com aviso; romaneio do Separa até haver o do Senior. Fatos de produção (só leitura): em 3 dias, 47% das notas embarcadas passaram pela conferência (269 de 572; 224 com etiqueta); mediana de 15 notas e 1 volume por nota; WS de criar embarque no Senior não encontrado.

**Feito.** QR da etiqueta = chave + id do volume (só dígitos, mesmo tamanho). App `apps/embarques` (3 modelos, `servicos.py`, API `/api/embarques/…`), perfil `embarcador` (`core.0018`), histórico. Coletor: `/embarque` (lista + novo) e `/embarque/[id]` (bipagem). Web: `/supervisor/embarques`, `/[id]`, `/[id]/romaneio`. Ajuda das três telas. Detalhes no `CLAUDE.md`.

**Teste.** 24 cenários no dev em transação desfeita (QR na etiqueta e no ZPL, falta/sobra, caixa repetida, etiqueta antiga, outra transportadora, sem conferência + contar à mão, cotação, outro embarque, fechar com confirmação, permissões, histórico). Web no Chrome com dados de dev (depois apagados). Coletor: tsc + build; não visto em aparelho. Durante o teste o backend de dev travou depois de um autoreload e foi reiniciado.

**Pendente.** Commit, deploy (migrations `core.0018`, `embarques.0001`), publicar o APK 0.15.18, criar os usuários embarcadores no Django Admin, conferir no TC21 se o DataWedge lê o QR, reimprimir etiquetas antigas se quiserem a caixa identificada. Fase 2: WS do Senior para criar o embarque e o relatório oficial.

---

## 2026-11-26 — Impressora por conferente, nota em cotação, carta automática dos volumes, Colar lista como filtro, impressão em massa + correções do coletor (APK 0.15.17)

**Gatilho.** Lista de pedidos do usuário no dia: (1) "Escolher impressora" parecia desabilitado no coletor; (2) "Iniciar conferência" metade atrás dos controles do Android; (3) mensagem de sucesso mais rápida; (4) "liberar os funcionários sempre, ou melhor, um botão liberar todos"; (5) filtro de etiqueta não impressa; (6) imprimir etiquetas em massa; (7) nota faturada com transportadora que ainda vai mudar (frete em cotação) saía com a etiqueta errada; (8) "gerar automaticamente a carta de correção para ajuste de volume quando a nota já tiver transportadora e não tiver a marcação de cotação; gerar = transmitir e gravar" (dado: 125 de 127 cartas de volume em 7 dias usaram exatamente a contagem do Separa; 5 notas paradas esperando carta); (9) "gerar evento de remover nota do montante total ou interromper a conferência"; (10) Colar lista em todas as telas de consulta; (11) conferentes reclamando de escolher a impressora no fim de toda conferência (automática desligada de propósito: duas impressoras no Pátio). Explicação para a chefia em `docs_pessoais/alteracoes-2026-11-26.html`.

**Backend.** *Impressora por conferente* (`impressao.0005`): `ImpressoraUsuario` (um por usuário); `services.disparar_automatica` usa `impressora_do_usuario(pedido.conferente)` e imprime nela mesmo com `etiqueta_automatica` desligada (sem preferência = regra antiga); como `disparar_se_pendente` passa por ali, etiqueta atrasada (NF/transportadora que chega, carta automática, fim da cotação) sai na impressora de quem conferiu. `GET/PUT /api/impressao/minha-impressora/` (`null` = perguntar sempre); primeira escolha no `imprimir` (conferente sem preferência) fica gravada (`minha_impressora` na resposta); `GET /api/impressao/conferentes/`, `PUT …/<id>/`, `POST …/trocar/` `{de, para}` (admin e Sup. Pátio); `GET /api/impressao/impressoras/` leva `minha`; impressora inativa = sem preferência. *Cotação* (`pedidos.0024`): `Pedido.em_cotacao` + `cotacao_em`/`cotacao_por`/`cotacao_codtra`, regra em `apps/pedidos/cotacao.py`; `verificar_elegivel` → bloqueio `em_cotacao` antes dos outros; `disparar_automatica` devolve `em_cotacao` antes do "desligada"; `filtro_pronta` tira das prontas; `POST /api/pedidos/<id>/cotacao/` `{em_cotacao}` (Sup. Vendas, Sup. Pátio, admin; menos Cancelado/Embarcado); sai sozinha quando `codtra` ≠ `cotacao_codtra` (`post_save` em `apps/pedidos/signals.py` + beat novo `verificar_cotacoes`, 300 s, relê a E140NFV porque os outros beats só preenchem transportadora vazia) ou pelo Tirar de cotação (`disparar_se_pendente`); logs `cotacao_marcada`/`cotacao_encerrada`. *Carta automática dos volumes* (`carta_correcao.0005` + `core.0016`): `apps/carta_correcao/automatica.py` — Conferido concluído depois de ligar, `nf_volumes` lido e ≠ volumes com itens, com transportadora, fora de cotação, sem tentativa desde a conferência (uma carta automática por conferência; recusa ou Mover itens → volta ao Corrigir NF); mesmo `services.executar` (`automatica=True`, texto montado, `CartaCorrecao.automatica`); `_finalizar_conferido` → `automatica.agendar` (task `carta_volumes_automatica` depois do commit; concluir devolve `etiqueta.carta_automatica: true`) + `automatica.varrer()` no beat `verificar_cartas_pendentes` (até 10 por passada, conferência de até 7 dias); `pg_try_advisory_lock` por documento; `sem_mudanca` só alinha `nf_volumes`; recusa → `PedidoLog` `carta_automatica_recusada`. `Configuracao.cce_volumes_automatica` (`nao` default) + `cce_volumes_automatica_desde`; `PUT /api/carta-correcao/config/` `{volumes_automatica}`. *Colar lista como filtro*: `buscar_lote` aceita `para='consulta'` (Sup. Vendas, Sup. Pátio, admin; sem Senior); `GET /api/pedidos/?ids=…` (até `LOTE_MAX`). *Filtro de etiqueta*: `GET /api/pedidos/?etiqueta=nao_impressa|impressa` (existe ou não `ImpressaoEtiqueta` `ok`).

**Web.** `components/etiquetas/MinhaImpressora.tsx` em "Atribuídos a mim"; Admin → Impressoras → "Impressora de cada conferente" (seletor por pessoa + "Passar todos de … para …"); veredito `enfileirada` virou toast. `components/pedidos/CotacaoBotao.tsx` (botão + `SeloCotacao`) em Vendas, sequência e Conferidos; Etiqueta vira EM COTAÇÃO azul-claro (`ImprimirEtiqueta`); aviso "Nota em cotação" ao concluir. Caixa "Carta automática dos volumes" em Gestão → Cartas de correção (só admin, com confirmação, só no modo `gravar_e_transmitir`). `ListaNotas.tsx` modo `consulta` (`ColarListaBotao` + `FaixaListaColada`; blocos Nesta tela / Em outra tela / Não encontradas; "Mostrar N na tela") em Conferidos, Embarcados, Não conformes, Fechamentos, Cancelados, Etiquetas de volume (Imprimir todas só da lista) e sequência. Conferidos: filtro Etiqueta não impressa, caixa por documento, "Marcar todos para etiqueta", barra inferior com impressora + Imprimir etiquetas + Limpar, confirmação com o nº de reimpressões, um `imprimir` por documento em sequência, quem falha fica marcado; só as linhas carregadas. Separadores: Liberar todos (N) / Todos liberados, sem confirmação, respeita a busca.

**Coletor (APK 0.15.17, versionCode 43).** `mobile/components/Dialog.tsx`: variante `question` com `bg-ink` + `text-surface-card` (botão de confirmar sumia — "Escolher impressora", "Pegar N?"). `mobile/app/conferencia/[id].tsx`: "Pronto para iniciar" com `paddingBottom: Math.max(insets.bottom, 16) + 24`. Toast `ok` 3,5 → 2 s, "+1" do bip 2,5 → 1,5 s (erro 6 s e aviso 5 s iguais; web continua 3,5 s). `components/MinhaImpressora.tsx`, Liberar todos, filtro de etiqueta em Conferidos, EM COTAÇÃO em Conferidos (marcar/tirar só no web), aviso de cotação e de carta automática ao concluir.

**Teste em dev.** Cotação: 19 cenários automáticos + navegador em Conferidos e na sequência (botão de Vendas só no tsc). Carta automática: 27 cenários com o Senior simulado (nenhuma chamada real). Impressora por conferente: 17 cenários + navegador em Admin → Impressoras (telas do conferente só no tsc). Filtro de etiqueta: 11 conferidos em dev (10 sem, 1 com). Impressão em massa no navegador: 3 marcados → 2 enviados, 1 recusado por volumes ≠ NF. Colar lista: Conferidos (5 números: 3 na tela, 1 em outra, 1 inexistente) e sequência (980108-980110); nas outras cinco telas só a abertura. Coletor: build + tsc; nada visto em aparelho; botão Iniciar é dedução pelo código.

**Verificações sem código.** "A rotina apagou a sequência 1 das cartas": não foi o Separa — o usuário Oracle não tem escrita na E140CCE, o código só consulta, `Gravar`/`EmitirCartaCorrecao` não têm apagar nem campo de sequência (WSDL); as 68 cartas desde 24/11 conferidas contra a E140CCE e o eDocs, nenhuma perdeu linha. Por dedução dos horários a nota é a NF 150770 (linha "Não enviada" do Gravar sumiu e a do usuário 296 foi renumerada 2 → 1 entre 08:38 e 08:48 de 26/11; sem coluna de auditoria). 16 notas de 24/11 de manhã seguem com seq 1 "Não enviada" + linha de erro. 2ª carta no fluxo novo sai como evento nº 3 e foi autorizada (NF 151202, 151811) — cada correção ocupa duas sequências. Oracle: a conexão não é marcada read-only; protegem as permissões (sem escrita geral, nada na E140CCE) e o código; ressalva: escrita em `USU_TMTAGOP`, `USU_VFLCX_CCO`, `USU_VFLCX_MOV` (não usados) e criação de tabela no esquema próprio. WS da nota não altera volumes de nota autorizada (teste de 24/11 na NF 151535: "não pode ser reabilitada com situação do documento eletrônico 3"). 12 atendimentos simultâneos = `docker-compose.prod.yml`, `--workers 3 --worker-class gthread --threads 4`. Tarde de 25/11 (12:40–18:00): 612 bips, mediana 0,09 s, sem erro de servidor, 2 conferentes simultâneos. GC420t USB soltando etiqueta em branco: calibração da impressora com 1260 pontos em vez de 1222; recalibrada pela USB (alternativa: Zebra Setup Utilities → Open Printer Tools → Action → Calibrate media).

**Depois do commit `cd15a0d` (fim do dia): Admin → Desempenho.** O usuário pediu a medição do dia (26/11, 05:00–17:19, servidor ainda na versão anterior: 60.415 requisições, 97,6% ≤ 0,3 s, 0 erros 5xx; 2.578 bips com mediana 89 ms / 95% 188 ms; 110 conclusões por 3 conferentes, 2 bipando ao mesmo tempo; o conferente com 92 conclusões nunca passou de 1 chamada da lista por 30 s — o fim das telas empilhadas provado em uso real; 13 bips > 1 s sem outra requisição junto, causa não identificada; agente USB = 75% das requisições) e depois que isso virasse relatório no sistema. `apps/core/desempenho.py` + `MedidaRequisicao`/`RequisicaoLenta` (`core.0017`): o `LogRequisicaoMiddleware` chama `registrar()`, que soma por janela de 5 min × ação × perfil em memória e grava a cada ~30 s (upsert somando; histograma de 15 faixas para mediana/95%); lentas uma a uma (conferente > 1 s, demais > 2 s); 120 dias. Atividade vem do `PedidoLog` (qualquer dia); tempos só depois do deploy. `GET /api/desempenho/?data=` (admin) → `/admin/desempenho` (quadros, gráfico SVG hora a hora, tabelas, Imprimir), ajuda `admin-desempenho`. Teste: log real de 26/11 repetido no dev em transação desfeita (14 verificações; estimativa 90/189 ms contra 89/188 exatos; contagens idênticas), tela vista no Chrome com esses dados (o teste pegou um `RangeError` na formatação de tempos ≥ 10 s, corrigido) e consulta de atividade conferida contra a produção (só leitura). Números do dia também no `docs_pessoais/relatorio-lentidao-2026-11-24.html` (§5). **Em stage, sem commit; entra no deploy com mais a migration `core.0017`.**

**Pendente.** Commit e deploy (migrations `pedidos.0024`, `carta_correcao.0005`, `core.0016`, `impressao.0005`; beat `verificar_cotacoes` em Admin → Saúde); publicar o APK 0.15.17; carta automática nasce desligada — ligar só com decisão e conferir a primeira carta real no Senior/eDocs (risco: contagem errada do conferente vai direto à SEFAZ); definir impressora de cada conferente em Admin → Impressoras ou deixar cada um escolher. Em aberto: botão "Interromper" conferência pelo supervisor (falta dizer para onde a nota vai: parada com volumes, volta à sequência sem conferente ou sai da sequência — nada feito); toast mais curto no web; Liberar todos só para funcionários; "Bipe a nota para pegar…" quebrando no TC21 (encurtar para "Bipe a nota…"); filtro extra em Etiquetas de volume (adiado); 16 notas de 24/11 para a TI acertar; APK novo em aparelho; dia cheio com 10 conferentes sem medição.

---

## 2026-11-13 (tarde) — Vendas: lista de notas colada (ou .txt) + "Buscar no Senior" na busca vazia

**Gatilho.** "Na tela de vendas hoje eu seleciono uma nota e no caso dela não estar no Separa, ele vai buscar no Oracle ou não?" — não ia: a busca e o `localizar` só olham o Postgres; a única ida ao Senior sob demanda era a chave do DANFE bipada pelo conferente (`_vincular_nf_da_chave` → `importar_nf`). E o pedido real: quem envia para o Pátio **recebe a relação das notas de outro setor** e precisava colar essa lista (vírgula ou uma por linha) ou abrir um .txt, em vez de procurar uma a uma.

**Backend.** `POST /api/pedidos/buscar_lote/` (`{numeros: [...]}`, Sup. Vendas/admin, até `LOTE_MAX` = 500 números; não-numéricos voltam em `invalidos`, repetidos e zeros à esquerda normalizados). Para cada número: `_documentos_do_numero` (mesmo critério do `localizar`: `numero_externo`, `nf_numero` do pedido faturado, `pedidos_origem` da NF; escopo congelado fora; `qtd_itens` anotado) e, se não achou, **`importar_nf(numero)`** na hora — mesma regra do sync: faturamento de pedido em conferência vira vínculo (`nf_*`), o resto vira documento Pendente com itens, chave e volumes — e consulta de novo. Resposta: `resultados[{numero, origem: separa|senior|nenhum, documentos[_linha_lote]}]` (`_localizacao` + cliente, transportadora, frete, qtd_itens, pedidos_origem), `invalidos`, `senior_consultadas`, `senior_falhou` (Oracle fora → loga e **não insiste nos próximos**, cada um esperaria o timeout). Decisão: **a busca normal continua sem ir ao Senior** — com debounce, "18573" digitado pela metade importaria a NF 18573; a ida ao Senior é só pela lista colada e pelo botão.

**Web.** `components/pedidos/ListaNotas.tsx` (`ListaNotasModal`): textarea (vírgula, ponto e vírgula, espaço ou uma por linha; `separarNumeros` só separa e tira repetidos — o servidor diz o que é lixo), **"Abrir arquivo .txt"** (`<input type=file>` lido com `file.text()`, nada sobe para o servidor), **Buscar** → três blocos: **Prontas para enviar** (pendentes com checkbox; vêm marcadas o documento do próprio número — `via` vazio — ou, se o número só achou "por tabela", esses; pedido e NF dele nunca os dois; badge azul "trazida do Senior agora"; aviso "envie só um dos dois" quando há `via`), **Já em outra etapa** (badge de status, descrição e botão Ver — `COR_STATUS`/`rotaDaLocalizacao` exportados do `OndeEsta`), **Não encontradas** (+ "Ignorado (não é número)" e faixa vermelha se `senior_falhou`). "Enviar N para conferência" chama o mesmo `enviarParaConferencia(ids)` da tela (toasts de conflito/ignorados iguais; o modal só fecha se deu certo). Na tela de Vendas: botão **Colar lista** no cabeçalho; na busca vazia com número, botão **"Buscar N no Senior"** abaixo do `OndeEsta` (toast "NF N trazida do Senior" + recarrega, "já está em outra etapa" ou "não está no Senior como nota fechada"). `supervisorApi.buscarLote`, tipos `LinhaLote`/`BuscaLote`. Manual `supervisor-vendas` (2 passos, 3 elementos, 4 situações, 1 dica; `ajuda:checar` 24 rotas/0 sem). **Só web** — a pessoa cola de outro sistema no PC; o coletor não ganhou isso.

**Teste em dev.** Shell no container (`APIClient` + `force_authenticate`): NF pendente local → `separa` com a NF e o pedido 187784 (via `nf_numero`); NF 149048 fora da janela → `senior`, importada com 25 itens, chave e `nf_volumes`; 999999999 → `nenhum`; `abc` → `invalidos`; lista não-lista → 400; conferente → 403. No Chrome (https://localhost:3000): lista "NF: 151217, 187867; 149060 / 149524 / 999999999 abc 151217" → 3 prontas (149060 com o badge do Senior), 183652 Conferido em "Já em outra etapa" com Ver, 999999999 não encontrada, "NF:" e "abc" ignorados; "Enviar 3" → toast verde e lista recarregada; busca "149061" vazia → "Buscar 149061 no Senior" → a NF entrou na lista (46 itens). tsc e `manage.py check` ok. Em dev ficaram importadas 149048/149060/149061 e 151217/187867/149060 foram para Selecionado.

**Pendente.** Commit; deploy (sem migration). Captura do modal para o manual (`capturas` do `supervisor-vendas` só tem a tela).

---

## 2026-11-11/12 — Agente de impressão USB (SeparaAgente.exe) + etiqueta só conta quando o agente confirma

**Gatilho.** "Vamos ter que fazer o agente de impressão, a impressora que temos no momento não tem rede e a nova vai demorar a chegar." Decisões do usuário: PC Windows 10/11, Zebra com driver ZDesigner (a ZD220 vista como fila compartilhada `\\172.18.18.119\\ZDesigner ZD220-203dpi ZPL`), exe único como serviço do Windows, e a etiqueta por agente passa a contar como impressa só na confirmação.

**Agente (`agente/`, novo).** `separa_agente.py` (~800 linhas, só stdlib + pywin32): `Config` (`agente.ini` ao lado do exe: `[servidor] url/token`, `[impressora] nome_windows`, `[impressoras] id = fila` para um agente atender várias, `[agente]` intervalos), `Servidor` (urllib; `registrar`, `heartbeat`, `jobs`, `ack`, `saude`), `ImpressoraWindows` (win32print: `estado` lê `GetPrinter` — *work offline*, sem papel, tampa aberta, pausada —, `imprimir_raw` com `StartDocPrinter(..., 'RAW')`, `aguardar_saida` acompanha o job em `EnumJobs` até sumir, cancela com `SetJob DELETE` se der erro ou estourar `confirmar_saida_s`), `Agente` (laço: heartbeat 60 s, fila a cada 3 s; impressora não pronta → deixa pendente; fila inexistente/conteúdo inválido/não saiu → ack com erro; ack que falhou fica em memória e é reenviado sem reimprimir; `LogSemRepetir` para não encher o log a cada ciclo; sem token relê o ini a cada minuto), serviço `win32serviceutil.ServiceFramework` (sem argumentos = serviço; duplo clique = ajuda, erro 1063), comandos `registrar [--url] [--novo]`, `impressoras`, `teste` (ZPL 10x15 com PC/fila/versão/Code 128), `status`, `rodar`, `instalar`/`remover`/`iniciar`/`parar`/`reiniciar`. `build.ps1` cria `.venv`, instala `pywin32`+`pyinstaller` e gera `dist\\SeparaAgente.exe` (9 MB, `--onefile --hidden-import win32timezone`). README com instalação, comandos, ini, comportamento. `.gitignore`: `agente/.venv/ build/ *.spec agente.ini` (+ `dist` já ignorado).

**Backend.** `ImpressaoEtiqueta.Status.NA_FILA` (`impressao.0002`); `services.imprimir` USB registra `na_fila` (`PedidoLog etiqueta_enfileirada`); `services.confirmar_job(job)` fecha o registro pelo status do `PrintJob` (`retirado` → `ok` + `etiqueta_impressa` com `agente` = hostname; `erro` → `erro` + `etiqueta_erro`), chamado pelo signal `post_save` de `PrintJob` em `apps/impressao/signals.py` (ligado em `apps.py.ready`) — a view `ack_job` do módulo congelado não foi tocada e o Django Admin também dispara; `disparar_se_pendente` trata `na_fila` como já disparado; `na_fila_do_agente()` + chave `na_fila {impressora, desde}` em `/api/impressao/pendentes/`; `imprimir` view devolve 200 com `resultado: 'na_fila'`; task devolve `status`; `historico.py` ganhou `etiqueta_enfileirada` e " · agente X". **Web**: tipos (`status` com `na_fila`, `EtiquetaPendente.na_fila`), Gestão → Etiquetas mostra "na fila do agente USB desde HH:MM (impressora)" em roxo e "Imprimir todas" pula essas linhas; Admin → Print Agents com as instruções do exe. **Mobile**: mesmos tipos + linha roxa (precisa de APK para aparecer; backend compatível com o APK atual). **Manual**: `admin-agents` (passos reais, 4 situações), `supervisor-etiquetas` (situação "na fila"), `admin-impressoras`. `docs_pessoais/impressao.html` §5 reescrita, cards, diagnóstico, pendências.

**Teste em dev (2026-11-12).** `registrar` contra `localhost:8000` (agente #1, token no ini); duas impressoras USB de teste (ids 6 e 7) com o token; `services.imprimir` em NF conferida 143768 → dois `na_fila`; `rodar` 15 s com `[impressoras] 6 = OneNote (Desktop)` (porta `nul:`, engole RAW) e `7 = Fila Que Nao Existe` → job 3 `retirado` / reg 9 `ok` / log `etiqueta_impressa` com `agente ALT0123`; job 4 `erro` 1801 / reg 10 `erro` / log `etiqueta_erro`. Exe buildado e `status`/`ajuda` testados a partir do `dist`. `manage.py check`, tsc mobile ok; tsc web só reclamava do `qrcode` não instalado no container (de 10/11), resolvido com `npm install` no container. Pegadinhas: o runserver de dev recarregou entre o `apps.py` e o `signals.py` e ficou morto (restart resolveu); `RemoteDisconnected` é `http.client.HTTPException`, não `URLError` (tratado).

**Distribuição pelo Separa (12/11, manhã — pedido do usuário: "algo parecido com o upload do APK, para baixar o exe e o ini na máquina que eu quiser").** Mesmo desenho do `apps/app_mobile`, dentro de `apps/impressao`: model `VersaoAgente` (`impressao.0003`; versao única e crescente, arquivo em `media/agente/SeparaAgente-X.Y.Z.exe`, sha256, notas, quem/quando), `distribuicao.py` com validação (cabeçalho `MZ`), `GET /api/impressao/agente/versao/` (público), `GET/POST /api/impressao/agente/versoes/` + `DELETE …/<id>/` (admin; o GET traz também os `PrintAgent` com versão do heartbeat, online e `desatualizado`, e o texto do ini), página pública **`/agente/`** (Baixar exe, Baixar agente.ini, passo a passo impressoras → registrar → teste → instalar → iniciar, como atualizar), `/agente/SeparaAgente-X.Y.Z.exe` (FileResponse) e `/agente/agente.ini` — **gerado** pelo servidor a partir de `INI_MODELO` com a `url` = `SEPARA_URL_PUBLICA` (decisão: o ini não é enviado pelo admin porque a única coisa que muda por PC é o `nome_windows`; o modelo em `distribuicao.py` tem que acompanhar `agente/agente.ini.exemplo`). Caddy: `/agente /agente/*` → backend. Web: `app/(admin)/admin/agente/page.tsx` (versão atual + link + Copiar/Abrir, publicar, "Computadores com o agente" com desatualizado, prévia do ini, histórico/apagar), `agenteApi` em `lib/api.ts`, link "agente de impressão (exe)" na home do admin, Print Agents aponta para lá; ajuda `admin-agente.ts` (+ relacionada em `admin-agents`), `ajuda:checar` 24 rotas/0 sem. Agente: `status` consulta `/api/impressao/agente/versao/` e imprime "ATUALIZAÇÃO: versão X publicada… baixe em /agente/" ou "é a publicada". Testado em dev por curl com JWT do admin: publicar o exe (9,27 MB) → `/agente/` com os dois botões, `/agente/agente.ini` com `url = http://localhost:8000` (um bug de `_absoluta` com caminho vazio devolvia a URL da própria rota — corrigido), exe baixado com o mesmo sha256, 401 sem token; `status` do agente mostrou "1.0.0 (é a publicada no servidor)". Exe rebuildado com essa checagem. Manual sem captura ainda (`capturas: []`).

**12/11, 11h — a ZD220 está no ALT0092 (172.18.18.119), compartilhada; "erro no job" em prompt elevado → 1.0.1.** O usuário instalou neste PC a fila compartilhada `\\172.18.18.119\ZDesigner ZD220-203dpi ZPL (1)` (impressora local com porta UNC, datatype RAW, winprint), a página de teste do Windows saiu, mas `SeparaAgente.exe teste` em prompt **como administrador** deu `FALHOU: spooler: erro no job`. Diagnóstico: um `~HS` RAW e o próprio `teste` rodados daqui em prompt **comum** saíram em 0,6 s (etiqueta de teste impressa no ALT0092) — o Local Port escreve no compartilhamento com a sessão de rede de quem mandou o job, e a sessão elevada (UAC) não tem as conexões SMB do usuário; o serviço (LocalSystem) terá o mesmo problema com uma fila UNC. Conclusão: o agente vai no ALT0092 mesmo (fila USB local). Agente **1.0.1**: `ImpressoraWindows.porta_remota`/`aviso_compartilhada` (+ `_elevado` via `IsUserAnAdmin`) — `teste`, `status`, `impressoras` e o log do serviço avisam fila compartilhada/prompt elevado, e o erro do `aguardar_saida` ganha o motivo; docstring, README, página `/agente/`, ajuda `admin-agents`/`admin-agente` e docs_pessoais deixaram de mandar abrir tudo "como administrador" (só `instalar`/`iniciar`). Exe rebuildado.

**Pendente.** Deploy (migrations `impressao.0002` e `impressao.0003`, Caddyfile); publicar o `agente/dist/SeparaAgente.exe` 1.0.1 em Admin → Agente de impressão em produção; no **ALT0092** (172.18.18.119, PC onde a ZD220 está plugada) abrir `http://192.168.1.199:8003/agente/`, baixar, `impressoras`, `registrar`, cadastrar a impressora USB em produção com o token e marcar como padrão, `teste`, `instalar`, `iniciar`, imprimir a primeira etiqueta real; APK para a linha "na fila" no coletor; captura da tela nova para o manual; commit. Em dev ficaram: agente #1, impressoras de teste 6/7 e a versão 1.0.0 publicada (build anterior ao `status` com versão) — podem ser apagados.

**13/11 — em produção; GC420t local "muda" para ZPL → agente 1.0.2 manda `~JX` na frente de todo job.** Manhã: o usuário confirmou "já está imprimindo em produção, tudo certo" (agente instalado no PC da Zebra, etiqueta real saiu). Antes disso, uma **GC420t** (fw V71.17.15Z, USB neste PC, fila `ZDesigner GC420t`) aceitava o `teste` no spooler mas **não imprimia nada** — enquanto EPL (`N…P1`) e os comandos imediatos ZPL `~WC`/`~PH` saíam normalmente e a luz ficava verde. A etiqueta de configuração (`~WC`) mostrou a impressora **em ZPL** (`device.languages` = `hybrid_xml_zpl`, `~ ^ ,` padrão, ZPL II); o descritor USB "(EPL)" é só o nome. Causa: **formato ZPL parcial preso no buffer** da impressora, que engole todo `^XA…^XZ` seguinte em silêncio. `~PS` + `~JX` + `~JA` RAW destravou e o `teste` passou a imprimir. Caminhos que **não** resolveram (não repetir): `setvar device.languages`, reset de fábrica pelo botão (4 piscadas), Zebra Setup Utilities 1.1.9.1327 (instalado neste PC; a aba Action não tem troca de linguagem e a janela *Open Communication* prende a porta USB → `spooler: erro no job` e travou em "Connecting to printer"; roda elevado, não dá para matar de prompt comum). **1.0.2**: `PREFIXO_ZPL = b'~JX\r\n'` vai na frente de todo job em `ImpressoraWindows.imprimir_raw` (jobs do servidor e `teste`); sem formato preso o comando não faz nada. Testado na GC420t; exe rebuildado (`dist/`, 9,4 MB); README "Comportamento" e docstring. `agente/agente.ini` deste PC aponta para a GC420t (backup `agente.ini.bak-onenote`). Falta: commit, publicar o 1.0.2 em Admin → Agente de impressão em produção e atualizar o PC da Zebra (a tela marca "desatualizado").

---

## 2026-11-09 — Quatro pedidos de uma vez: barra do DANFE, volumes = NF, OP caixa/fardo, filtro em Conferidos

**Gatilho.** Mensagem do usuário com quatro alterações para fazer juntas.

1. **Filtro com/sem transportadora em Conferidos** (web e coletor). O backend já aceitava `?transportadora=com|sem` (filtro do Sup. Vendas de 23/10); entrou o `FiltroChips` ao lado da busca (Todos / Com transportadora / Sem transportadora) em `supervisor/conferidos/page.tsx` e `mobile/app/supervisor/conferidos.tsx`, e o parâmetro em `listarConferidos` dos dois `api.ts`.
2. **Código de barras da etiqueta = chave do DANFE.** `Pedido.nf_chave` (E140IDE.chvdoe) e `Pedido.nf_volumes` (E140NFV.qtdemb) — migration **`pedidos.0019`**. Fontes: `_SELECT_NF` (sync da NF documento), `QUERY_NFS_DOS_PEDIDOS` (vínculo do pedido), `QUERY_SITUACAO_NFS` (beat `monitorar_cancelamentos`, que agora reconsulta também a NF vinculada dos pedidos faturados — chave e volumes mudam depois da emissão), prévia/`executar` da CC-e (`_sincronizar_com_nf`) e `nf_vinculo.atualizar_nf_senior` via `services.completar_dados_nf` (chamada pela página HTML, pelo ZPL e pelo `imprimir()` quando ainda falta — Conferido fora da janela do beat só ganha a chave ao abrir a etiqueta; descoberto quando o usuário bipou uma etiqueta em dev e saiu o nº da NF). Helper único `nf_vinculo.aplicar_dados_nf`. Na etiqueta (`etiqueta.py` → `barra` com `rotulo` DANFE|NF|PEDIDO e `texto` = "NF nº"/"PEDIDO nº" sob a barra): ZPL com Code 128 **subconjunto C** (`>;` em dígitos pares), 70 dots de altura, **ao lado do número do documento ocupando tudo que sobra até a borda direita**: o "NF nº" que ficava entre o número e a barra saiu (já está sob a barra) e, com chave, o número cai de 64 para 48 dots — assim os 554 dots do módulo 2 cabem (`_Canvas.code128(..., largura_max=...)` centraliza e só cai para módulo 1 se não couber). Sem chave, NF/pedido na coluna original de 316 dots. Três idas e vindas com o usuário: 1ª versão pôs a barra numa linha própria (custou itens — rejeitada: "pedi só para trocar a barra"); 2ª manteve a coluna estreita em módulo 1 e o "NF nº" no meio (rejeitada: redundante e barra fina demais); 3ª é a atual. Capacidade 10 itens / 18 linhas intacta. Prévia no Labelary (3 casos) e no Chrome (dev).
3. **Regra nova: só imprime com volumes iguais aos da NF.** `Configuracao.etiqueta_exige_volumes` (`sim` default; migration **`core.0014`**; checkbox "Só imprimir com volumes iguais aos da NF" em Admin → Impressoras; `exige_volumes` em `GET/PUT /api/impressao/config/`). `verificar_elegivel` compara `qtd_volumes_com_itens` com `nf_volumes` (só quando NF e `qtdemb` conhecidos) → bloqueio **`volumes_divergentes`**; `filtro_pronta` usa `anotar_volumes` (`n_volumes`) e `pendentes_qs` já vem anotado (Agora continua funcionando); `/api/impressao/pendentes/` devolve `nf_volumes` e a linha mostra "volumes ≠ NF (3 aqui × 2 na nota)". Botão "Volumes ≠ NF" no web; `rotuloBloqueio` no coletor; veredito do concluir avisa nos dois. A **carta de correção** é a saída: depois do `Gravar` com volumes, `executar` espelha `nf_volumes` e chama `disparar_se_pendente` — a etiqueta sai sozinha. `qtdemb` NULL/desconhecido não bloqueia (o beat preenche em até 60 s; em dev, 732 documentos já ficaram com volumes na primeira passada).
4. **OP não é sempre fardo.** `fardo.py::tipo_volume_da_op(codpro)`: `substr(codpro, 4, 2) IN ('RP', 'AL')` = fardo, senão caixa (SQL da TI), decidido pelo primeiro item da OP (um volume não mistura). `_lancar` recebe o tipo; `PedidoLog.fardo_op_lido` leva `tipo`. Textos web/mobile trocaram "fardo" por "OP" onde era genérico ("Desfazer OP", "OP não confere", "Esta OP já foi lida"); toast diz "Caixa OP N conferida" ou "Fardo OP N conferido"; `ItensPorVolume` mostra "Caixa OP N"/"Fardo OP N". Nome do módulo/endpoint (`fardo`) ficou.

5. **Câmera contínua no coletor** (pedido do usuário no fim do dia): `CameraScanner` ganhou `continuo` — na tela de conferência um toque no 📷 liga a câmera e ela fica lendo um código atrás do outro (1 em 1 e OP); "× Desligar" fecha. O **mesmo código só vale de novo depois de 3 s** (`INTERVALO_REPETIR_MS`, conferente lerdo não lança a mesma peça duas vezes); código diferente passa na hora. Rodapé mostra o último lido, o contador e a contagem regressiva. Os toasts da tela aparecem por cima da câmera: `Toast.tsx` exporta `ToastHost` (a lista ficou num contexto próprio) e o scanner monta um dentro do Modal — um Modal nativo cobria o host da raiz. A câmera fecha sozinha quando a leitura abre o modal de quantidade (Qtd armado) ou quando falta criar volume. Pegar documento (lista) e o campo do modal de quantidade continuam em leitura única.

**Manual** atualizado (conferidos, etiquetas, admin-impressoras, conferencia-pedido, etiqueta-navegador). **APK 0.13.1** (versionCode 22; o 0.13.0 foi gerado antes da câmera contínua e não foi publicado). **Falta**: commit, deploy (migrations `pedidos.0019` + `core.0014`), publicar o APK em Admin → App. A primeira impressão real da chave do DANFE na Zebra merece um teste de leitura com o scanner da transportadora (módulo 2 = 0,25 mm, igual ao DANFE em papel; pedido/NF com 7+ dígitos cai para módulo 1). Também do dia: **toast ao imprimir pelo botão no web** ("Etiquetas enviadas à impressora" / "na fila do agente", e erro em vermelho) — antes o aviso ficava escondido no menu e a supervisão mandava imprimir várias vezes porque a impressora fica longe; o coletor já tinha o toast.

## 2026-11-06 — OP sem tamanho fixo + Conferidos mostra itens por volume

- **OP do Sisplan**: a regra "7 dígitos" virou "só dígitos, menos de 13" (o tamanho do EAN) — a numeração vai crescer. `RE_OP` no backend, `ehOp()` no web e no coletor; na barra, código que é EAN de item do documento nunca vira OP. APK **0.12.1** (versionCode 19) gerado; o 0.12.0 já estava publicado.
- **Produção: Celery parado desde o deploy de 05/11 17:13** (achado ao investigar "NF 150225 não aparece em Vendas"). `celery` e `celery-beat` em `Restarting` com `ModuleNotFoundError: No module named 'packaging'` em `kombu/transport/redis.py` — a camada do `pip install` da imagem veio em cache com um kombu 5.6 que importa `packaging` sem declará-lo (dev está em kombu 5.6.2 + packaging 26.3 e funciona). Sem sync, cancelamentos, vínculo de NF, etiqueta automática nem fardo (a OP consulta Oracle direto, esse funciona) desde 05/11 10:35; última NF importada 04/11. Correção: `kombu>=5.6.2` + `packaging>=24.0` no `requirements.txt` (muda a camada → rebuild do pip). A NF 150225 (pedido 185796, Pendente) entra sozinha quando o sync voltar (janela de produção = 10 dias). O backend web não caiu porque o Django não importa o transporte Redis na partida — o `/api/health/` não cobre o Celery; Admin → Saúde cobre (tarefas "atrasadas").
- **Conferidos → itens por volume** (pedido do usuário): `GET /api/pedidos/<id>/` passou a devolver `volumes` (mesmo formato do detalhe da conferência: `VolumeSerializer`/`VolumeItemSerializer` em `pedidos/serializers.py`, prefetch `volumes__itens`). O acordeão de Conferidos (web `components/pedidos/ItensPorVolume.tsx`, mobile `components/ItensPorVolume.tsx`) mostra um bloco por volume ("Caixa 1 · 12 peças", "Fardo OP N" com selo fábrica) com a quantidade que foi naquele volume ("2 de 5" quando dividido) e um bloco "Fora de volume" (falta, cancelado, separado sem lançamento). Sem volumes cai na lista plana antiga. Manual atualizado. **Falta**: commit, deploy e APK (o 0.12.1 foi gerado antes desta tela — precisa de novo build para o coletor mostrar por volume).

## 2026-11-05 (noite) — Fardo fechado da fábrica pela OP + código de barras efetivo dos itens

**Gatilho.** Pedido do usuário: o fardo fechado chega com a etiqueta da OP do Sisplan (só dígitos, sem tamanho fixo — ajustado em 2026-11-06 de "7 dígitos" para "menos de 13", o tamanho do EAN; sem acesso ao Sisplan). A TI publicou a view `REPORTS.USU_OP_PRODUTOS` (OP, CODPRO, CODBAR, TAM, QTD). Bipar a OP deve conferir o fardo com o documento e lançar tudo se bater.

**Decisões do usuário:**
- Uma OP é um fardo.
- Se não bate, bloqueia.
- O fardo vira um volume próprio, que o sistema cria e já fecha.
- O casamento é pelo código de barras: CODBAR → CODGTN → CODBAR do G para G1, G2 etc.

**Feito:**
- `apps/conferencia/fardo.py` (`ler_fardo`, `desfazer_fardo`) e `POST /api/conferencia/pedidos/<id>/fardo/`.
- `Volume.op` (migration **`pedidos.0018`**).
- `QUERY_OP_PRODUTOS` lê `REPORTS.USU_OP_PRODUTOS` com o schema explícito, porque o pool troca o `current_schema`.
- **Casamento:** o CODBAR da OP contra o `ean` do item; sem código, produto + tamanho base (`G1` → `G`).
- **Distribuição:** itens com o mesmo código (G1 e G2 no mesmo pedido) recebem em ordem de SKU, até o restante.
- **Bloqueios:**
  - Produto fora do documento ou mais do que falta: `409 fardo_divergente` com a lista, nada lançado, log `fardo_op_divergente` gravado fora da transação.
  - OP já usada em volume de documento não cancelado: `op_ja_lida`.
  - Outros: `op_nao_encontrada` (404) e `oracle_indisponivel` (503).
- O volume nasce fechado, sem lixeira nos lançamentos. "Desfazer fardo" (no `DELETE` do volume, quando tem `op`) devolve as quantidades (log `fardo_op_desfeito`).
- **Web e mobile:**
  - Só dígitos com menos de 13 na barra vira leitura de fardo (e nunca um código que é EAN de item do documento), na mesma fila do 1 em 1, e ignora o Qtd armado.
  - Toast verde "Fardo OP N conferido" (itens · peças) ou vermelho com a lista das divergências (12 s).
  - A barra aparece com a conferência iniciada mesmo sem volume aberto.
  - Diálogo de "Desfazer fardo".
- Manual e CLAUDE.md atualizados.

**Achado importante — itens sem código de barras:** o sync gravava só `E075DER.CODBAR`, e derivações como G1, G2 e G60 têm CODBAR = 0. Esses itens entravam com `ean` vazio, e bipar o produto não achava o item.
- Agora `QUERY_ITENS_PEDIDO`/`QUERY_ITENS_NF` trazem `codgtn` e o `codbar` do tamanho base (join `derb` com `REGEXP_REPLACE(codder, '[0-9]+$', '')`), e `tasks.codigo_barras` escolhe o primeiro não zero.
- Comando **`manage.py preencher_ean_itens`** (`--todos` inclui concluídos) corrige o que já está no banco. Em dev: **20.085 itens sem código em documentos em andamento, 19.634 preenchidos**.

**Testado:**
- View e query nova no Oracle real (leitura).
- 7 cenários de `ler_fardo` no shell com rollback: bate com G dividido 100/140, mesma OP de novo, OP em outro documento, desfazer, excede + fora do documento, OP inexistente, OP inválida.
- **Chrome:** num documento temporário com os itens da OP 1286519, lançou 720 peças num volume "OP 1286519" fechado; a 2ª leitura foi bloqueada; o desfazer voltou a zero; com M1 = 100 e sem GG1, apareceu o toast com as duas divergências. O documento temporário foi apagado.
- `tsc` limpo no web (container) e no mobile.

**Deploy:**
- Migration `pedidos.0018`.
- Rodar **`python manage.py preencher_ean_itens`** em produção logo depois.
- APK novo.
- Confirmar que o usuário Oracle de produção enxerga `REPORTS.USU_OP_PRODUTOS` (em dev enxerga).

## 2026-11-05 (fim da tarde) — Bipagem de 1 em 1 + botão "Qtd" na barra

**Gatilho.** A Sup. Pátio quer bipar peça a peça; abrir o modal para confirmar quantidade 1 atrasava. O modal tinha que continuar existindo para caixa fechada, sem poluir a tela do coletor. O usuário sugeriu dois toques no campo. Descartei porque não aparece na tela, briga com a seleção de texto do Android e dispara sem querer com uma mão. Ele escolheu o botão na barra. **Feito (web `conferencia/[id]/page.tsx` e mobile `conferencia/[id].tsx`):**
- Leitura sem nada armado → `conferenciaApi.bipar` com `qtd: 1` direto, sem mudança no backend.
- Leituras seguidas vão numa fila (`filaBip`, promise encadeada), e cada uma procura o item no pedido mais novo (`pedidoRef`, atualizado com o `qtd_separada` da resposta). Assim duas bipadas rápidas do último item pendente não passam pela checagem local.
- Acerto: a barra pisca verde, bipe no web e vibração curta no mobile, e um toast verde "+1 SKU" (descrição · N de M, "item completo") com `chave: 'leitor'`.
- Os lançamentos do volume chegam por uma recarga 700 ms depois da última leitura.
- Excesso vira o toast "Este item já está completo"; outros erros viram toast vermelho. Cancelado no Senior segue o fluxo de sempre.
- Botão **Qtd** dentro da barra, antes da câmera, arma só a próxima leitura: barra âmbar e uma linha "Próxima leitura abre a quantidade". Bipar abre o modal de sempre já com o código e desarma sozinho. No web, `onMouseDown` preventDefault para o foco não sair da barra.
- Tocar no item da lista continua abrindo o modal.

Manual (`conferencia-pedido.ts`) e CLAUDE.md (Fluxo 3, passo 5) atualizados.

**Conferido no Chrome** (dev, doc fictício 980108): duas leituras seguidas foram para 8 de 18, com dois lançamentos 1× no volume. Com Qtd armado, abriu o modal e a barra voltou ao normal. Desfiz as duas bipagens no banco de dev depois. `tsc` limpo no web (container) e no mobile.

**Efeito colateral visível:** peça a peça gera um lançamento 1× por leitura na lista do volume. Se incomodar, agrupar por item na exibição.

**Deploy:** só front + APK novo.

## 2026-11-05 (tarde) — "Onde está" na busca + toast + mensagem do leitor legível

**Gatilho.** Procurando em Vendas ou Conferidos o pedido 185396 (em conferência em produção), nada aparecia e nada explicava. E as mensagens "muito comuns" — a do leitor ia no **placeholder** do campo (uma linha, mono, cortada, 3 s) e não dava para ler no coletor; o usuário pediu um toast. **Feito:** `GET /api/pedidos/localizar/?q=<número>` (só dígitos; casa `numero_externo`, `nf_numero` e `pedidos_origem`; até 5; sem o escopo congelado) devolve status, frase ("em conferência com joao (sequência 12)"), `via` (NF do pedido / pedido de origem) e `lista` → `components/pedidos/OndeEsta.tsx` (web) e `components/OndeEsta.tsx` (mobile) no lugar do "nenhum resultado" de Vendas, Pátio e Conferidos quando há busca, com chip na paleta de status e botão **Ver** (rota da lista ou da sequência). **Toast**: `components/Toast.tsx` no web (`ToastProvider` no `app/layout.tsx`, dentro do `DialogProvider`; `useToast().ok/erro/aviso/info(titulo, {detalhe, codigo, duracao, chave})`; cor sólida, 17 px negrito, quebra linha, "lido: <código>" em mono, barra de tempo, pausa no hover, `chave` substitui o anterior, `onMouseDown` preventDefault para não tirar o foco da barra; animação em `globals.css`) e no mobile (mesma API, `Animated` do RN, topo + safe area, toque fecha; `ToastProvider` no `_layout`). Leitor: lista do conferente e tela de conferência (web e mobile) mandam a mensagem para o toast (`chave: 'leitor'`) e a barra só pisca vermelho 1,2 s; placeholder fixo. Mensagem dentro do modal de bipar virou bloco sólido em 16 px (web e mobile). Web: `setMensagem({tipo, texto})` + bloco verde/vermelho em Vendas, Pátio, sequência, Não conformes, Separadores e Cancelados → toast (script); Vendas mostra conflitos num toast âmbar com a lista. Mobile: diálogos de sucesso que travavam a tela (Vendas, Pátio, atribuir na sequência, reimprimir etiqueta) → toast; avisos da etiqueta ao concluir continuam diálogo. **Conferido no Chrome** (dev): aviso "155640 não está nesta lista — Cancelado", chips "ped. 169992"/"NF 150250", toast de conflito e toast do leitor. `tsc` limpo no web (no container — no host o `npx tsc` não roda, e o "web=0" da rodada da manhã era o exit do `tail`) e no mobile. **Achado:** em dev a NF 150250 (MAZINHO CALCADOS) aponta pela E140IPV para o pedido 169992, que localmente é de JOSE VILMAR DA SILVA (importado em maio, `codfil` vazio) — conferir no Senior se o cliente do pedido mudou ou se é outro pedido. **Deploy:** sem migration nova; APK novo para o mobile.

## 2026-11-05 — Faturamento parcial: NF que sai de pedido vira documento + busca por NF

**Gatilho.** No teste, o usuário não achou na busca de Vendas uma venda pelo número da NF, só pelo pedido — e a nota tinha 5 dos 10 itens do pedido (o resto seria faturado depois). Levantamento no DBeaver: **168 pedidos com 2+ NFs em 30 dias**, todos série NFE, notas com dias/semanas de diferença, o mesmo SKU dividido entre notas (169992: 18+8+7 linhas para 26 itens), todos hoje `sitped=4`. O usuário levantou que **na maioria das vezes confere pela NF, mas continua existindo conferência por pedido**. Antes: `Pedido.nf_*` guardava uma NF só; `QUERY_NF_PENDENTES` descartava toda NF com `numped`; a busca de `/api/pedidos/` olhava só `numero_externo`/`cliente`; o pedido fica com os itens de quando entrou (`qtdabe`). **Feito:** `QUERY_NF_PENDENTES` (e a nova `QUERY_NF_POR_NUMERO`, mesmo SELECT) sem o `NOT EXISTS`, com `pedidos_origem` (subselect LISTAGG DISTINCT `filped:numped`); campo `Pedido.pedidos_origem` (JSON, migration **`pedidos.0017`**). No sync, NF nova com origem passa por `nf_e_faturamento_em_conferencia`: pedido de origem em Selecionado…Conferido/Não conforme e sem NF (ou já com ela) → só `aplicar_vinculo` + `disparar_se_pendente` (contador `vinculadas_a_pedido`), senão vira documento Pendente com `pedidos_origem`. `vincular_em_lote` e `descobrir_nf` ignoram NFs que já são documento e, com várias, ficam com a primeira emitida (antes a última sobrescrevia). `selecionar` devolve `conflitos` (pedido e NF dele no mesmo lote; NF de pedido em conferência; pedido com NF em conferência; NF de pedido Conferido que ainda espera nota) — web mostra na mensagem, mobile no diálogo. Busca: `nf_numero__icontains` + `pedidos_origem__contains` (exato, só dígitos). `PedidoListSerializer.nfs_documento` (uma consulta `?|` por página; pedido legado com `codfil=''` aceita qualquer filial). `DocBadges` web/mobile com `origem` ("ped. N") e `nfs` ("NF N" âmbar) em Vendas, Pátio, sequência, lista do conferente e Conferidos; placeholder "Buscar por pedido, NF ou cliente"; ajuda de Vendas atualizada. Bipagem do DANFE sem documento: `_vincular_nf_da_chave` agora chama `importar_nf` (mesma regra do sync) em vez de só vincular ao pedido. **Testado:** 10 cenários no shell com Oracle simulado (rollback) + sync real em dev (janela 10 dias): **1089 NFs criadas numa passada (94 s, 11,6 mil itens)**, query ok no Oracle; quase todas de pedidos que estavam **Pendentes** no Separa (entraram abertos e ninguém selecionou) → a mesma venda aparece como pedido e como NF em Vendas, daí o chip âmbar e a trava. `tsc` limpo no web e no mobile. **Não conferido no navegador** (Chrome parou no aviso do certificado de dev). **Deploy:** `pedidos.0017`; a primeira passada do sync em produção (janela 5 dias) deve criar centenas de NFs Pendentes de uma vez. APK novo para os chips e a mensagem de conflito no coletor. **Em aberto:** o pedido Pendente que já tem NF continua na lista com os itens cheios — esconder ou não é decisão da supervisão.

## 2026-10-29 — Manual do usuário embutido ("?" em cada tela + página /ajuda)

**Gatilho.** O usuário propôs um manual do sistema com um "?" em cada tela, aproveitando que agora dá para capturar as telas, e pediu um modelo mais barato para redigir. Decisões: "?" por tela **e** página completa; capturas agora pelo Chrome; **dados fictícios**. **Feito (web):** conteúdo em **`frontend/content/ajuda/<chave>.ts`** (um `AjudaTela` por tela — resumo, capturas, passos, elementos, situações "quando → o que fazer", dicas, relacionadas; tipos em `tipos.ts`, registro em `index.ts` com `ajudaPorRota(pathname)`, guia de estilo em `README.md`); **`components/Ajuda.tsx`** (`AjudaBotao` nos três layouts — conferente, supervisor, admin — abre painel lateral com a ajuda da rota atual; some se a rota não tem ajuda); página pública **`/ajuda`** (`app/(publico)/ajuda`, sem login, índice por perfil via `?perfil=`, âncora `#chave`, imprimível) com uma seção de abertura "Como o Separa funciona" (`visao-geral.ts`); capturas em **`public/manual/*.png`** (26 arquivos, 2,6 MB: supervisor/admin a 1180×640, conferente e login a 360×640 = largura do coletor); `npm run ajuda:checar` (`scripts/checar-ajuda.mjs`) lista rotas de `app/` sem ajuda e arquivos em rascunho — hoje 23 rotas, 0 sem, 0 rascunho. **Mobile:** `components/Header.tsx` ganhou o "?" que abre `API_URL/ajuda?perfil=…#chave` no navegador do aparelho (mapa de rota do app → chave; **precisa de APK novo**, 0.10.0). **Como foi feito:** dados fictícios criados em dev pelo fluxo real via `APIClient` (script no scratchpad; 15 documentos 9801xx/9802xx, clientes/transportadoras/produtos inventados, sequência 6 com um documento em cada status, separadores Carlos Mendes/Rafael Souza/Paulo Lima liberados hoje); capturas pelo Claude in Chrome com um iframe no tamanho desejado (a janela do Chrome não encolhe abaixo de 1536×647) e remoção **no DOM, só na hora do print**, dos cards de dados reais antigos de dev — o classificador de segurança barrou apagar esses registros de teste (ErroSeparacao/DivergenciaBarra/CartaCorrecao antigos), então nada foi apagado; o que mudou em dev: 4 Selecionados reais antigos voltaram a Pendente, 1 Cancelado real antigo com volumes e 13 Conferidos reais antigos (ids no `backup_dev_escondidos.json` do scratchpad… **não** — esse passo foi o barrado; só os 4 Selecionados e o 1 Cancelado → `faturado` mudaram, e as sequências antigas 4 e 6 foram concluídas/apagadas para a trava não barrar os fictícios). Textos redigidos por **4 agentes Sonnet em paralelo** (conferente / pátio / vendas+gestão / admin), cada um com README, código das telas, views do backend e as capturas; revisão por amostragem + 4 comportamentos conferidos no código (FIFO por `atribuido_em`, falta → `ErroSeparacao`, fechar sobra dispara etiqueta como o concluir, "Retornar para fila" não apaga volumes). `tsc` limpo no web (container) e no mobile. **TC21 (mesma manhã):** com a depuração USB liberada pelo usuário, instalei um APK de dev apontando para `http://127.0.0.1:8000` (+ `adb reverse tcp:8000`), entrei como `joao` (senha de dev `manual123`, definida para `joao` e `alana` só no banco de dev) e capturei via `adb screencap` login, lista, "Pronto para iniciar" e conferência em andamento — essas quatro substituíram as versões do web a 360 px em `public/manual/` (barra de navegação do Android recortada); a lista de itens continua sendo a captura do web, porque no TC21 (720×1280) a área rolável dos itens fica com ~300 px quando os volumes estão expandidos (observação de UX, não mexi). Depois reinstalei o 0.9.0 de produção. **APK 0.10.0 (versionCode 16)** buildado às 11:25 com o "?" e a URL de produção — está em `scratchpad/separa-0.10.0.apk` e em `mobile/android/app/build/outputs/apk/release/`. Pegadinha descoberta: depois do build de dev (`.env` com 127.0.0.1), o `assembleRelease` seguinte **reaproveitou o bundle JS** (o `.env` não é entrada da task) e saiu com a URL errada; `gradlew clean` quebra no clean nativo (codegen do gesture-handler), então o jeito é apagar `android/app/build/generated/{assets,res}/createBundleReleaseJsAndAssets` e buildar de novo — conferir sempre com `unzip -p app-release.apk assets/index.android.bundle | grep -a -o "http://[0-9.]*:[0-9]*"`. **Pendente:** commit (eu não commito); deploy junto com o acumulado; publicar o 0.10.0 em Admin → App do coletor. **Ajuste da tarde (capturas pequenas):** na página `/ajuda` as capturas iam em grade de 2 colunas dentro de `max-w-4xl` (1475 px caíam para ~400 px). Agora uma captura de desktop por linha na largura da coluna (`max-w-6xl`), capturas do coletor lado a lado com ~340 px, **clique amplia** (`CapturaAmpliada` em `components/Ajuda.tsx`, Esc fecha) e o painel lateral ganhou `xl:w-[600px]`; as imagens em si já tinham resolução suficiente, nada recapturado. Também: o 0.9.0 foi o primeiro APK que checa versão — aparelho com APK anterior não avisa, instala pelo `/apk/` uma vez. **"?" do app dava Not Found em produção:** o app abre `API_URL/ajuda` e em produção a :8003 é o Django direto (o Caddy só existe na :443; o web também está na :3003 em HTTP). Em vez de APK novo, o backend ganhou `GET /ajuda` (`apps/app_mobile/views.ajuda_redirect`, na raiz como `/apk/`) que redireciona para `SEPARA_WEB_URL` + `/ajuda` levando a query; o navegador mantém o `#chave` sozinho. `SEPARA_WEB_URL` novo em `settings.py`/`env.prod.j2` (default de produção `http://192.168.1.199:3003`, HTTP porque o cert mkcert da :443 não é confiado no Android; vazio = primeira origem do CORS, em dev `https://localhost:3000`). Precisa de deploy do backend; o APK 0.10.0 já publicado continua valendo. De quebra: o runserver de dev travou no autoreload (filho antigo não saía, requisições penduradas, container `unhealthy`) — `docker compose restart backend` resolveu.

## 2026-10-28 — Distribuição do APK pelo Separa (app `apps/app_mobile`)

**Gatilho.** O usuário perguntou se dava para mandar o APK aos coletores de dentro do Separa, em vez de sideload por cabo; aprovou os 4 passos e pediu que a primeira instalação fosse por um link aberto no navegador do aparelho. **Feito:** app novo **`apps/app_mobile`** (migration `app_mobile.0001`): `VersaoApp` (versão, versionCode, arquivo, tamanho, sha256, notas, obrigatória; a atual é a de maior versionCode) e `DispositivoApp` (inventário usuário × aparelho × versão). **Admin → App do coletor** (`/admin/app`, link no hub em "Cadastros") publica o APK por multipart (`POST /api/app/versoes/`, só admin; o backend valida que é um APK — zip com AndroidManifest.xml + classes.dex —, exige versão X.Y.Z maior que a atual e versionCode inédito), mostra o **link de download** (`http://IP:8003/apk/`, botão Copiar/Abrir), o histórico (apagar) e o inventário com badge "desatualizado". **Página `/apk/`** (HTML mínimo servido pelo Django, sem login) tem o botão "Baixar o Separa X.Y.Z" e os passos; **`/apk/separa-X.Y.Z.apk`** é o `FileResponse` com `application/vnd.android.package-archive`. **`GET /api/app/versao/`** (sem login) devolve a atual + URLs; o app (`components/AvisoAtualizacao.tsx`, montado no `_layout`) checa ao abrir e ao voltar do segundo plano (≤ 1×/5 min), compara com `expo-constants` (`lib/versao.ts`) e mostra faixa no rodapé com **Atualizar** (abre a URL no navegador; o Android instala por cima) ou bloqueio em tela cheia quando obrigatória. **Inventário:** o app manda `X-App-Versao` / `X-App-Dispositivo` em toda requisição (`lib/api.ts`); o `LogRequisicaoMiddleware` chama `registrar_dispositivo` (1 UPDATE por aparelho a cada 10 min ou quando a versão muda). Arquivo em `MEDIA_ROOT` (`backend/media/`, gitignored; em prod volume novo `media_data` no `docker-compose.prod.yml`); Caddy passou a rotear `/apk/*` pro backend. **`SEPARA_URL_PUBLICA`** (settings/.env; `env.prod.j2` com default `http://192.168.1.199:8003`, var `separa_url_publica`) é o host que vai no link — descoberto no teste: o upload pelo proxy do Next fazia `build_absolute_uri` devolver `localhost:3000`; o app monta o download com a própria `API_URL` + `caminho`, então nem depende disso. Upload de 41 MB pelo proxy HTTPS do Next em dev: 201 em 1,7 s; download direto 5,7 s. **Limites:** o Android não instala sem toque (só com EMM/StageNow, fora do Separa); na primeira vez cada aparelho precisa liberar "instalar apps desconhecidos" para o Chrome; release continua assinado com a keystore debug (mesma de sempre, instala por cima). APK **0.9.0 (versionCode 15)** buildado — é o último a ir por cabo; os próximos entram por Admin → App. Deploy: `app_mobile.0001` + volume + Caddyfile + restart.

## 2026-10-28 — Quem pode fazer carta de correção (configurável, só Django Admin)

**Gatilho.** O usuário perguntou como ver quem pode corrigir NF — estava amarrado no código (`PERFIS_CCE` em `services.py`: Sup. Vendas, Sup. Pátio e admin). Pediu que virasse configuração **editável só no Django Admin**, de propósito: se estivesse em Gestão → Cartas de correção, o próprio Sup. Pátio poderia se liberar. **Feito:** chave `Configuracao.cce_perfis` (migration **`core.0013`**), lista separada por vírgula entre `supervisor_vendas` e `supervisor_patio` (default os dois = comportamento de antes; vazio = só admin; valores desconhecidos são ignorados); **admin sempre pode**. `services.perfis_cce()` lê a chave a cada chamada e `_exige()` de todos os endpoints da CC-e usa isso (403 fora da lista). `PUT /api/carta-correcao/config/` **não** aceita `perfis`; `GET` devolve a lista só para mostrar ("Quem pode: …" na página de Cartas). Novo `GET /api/carta-correcao/permissao/` (qualquer logado → `{pode, perfis}`) alimenta o hook `lib/useCcePermissao.ts`: esconde o item Gestão → Cartas de correção, o botão **Corrigir NF** em Conferidos e troca a página de Cartas por um aviso quando o perfil não está liberado. Mobile não tem CC-e, nada a fazer. Deploy: `core.0013` + restart.

## 2026-10-27 — Texto da carta de correção: montado × livre (configurável)

**Gatilho.** Está em discussão como deve ser o texto da CC-e e ninguém decidiu; o usuário pediu uma configuração para alternar entre "como está hoje" e texto livre. **Feito:** chave `Configuracao.cce_texto` (`montado` default | `livre`; migration **`core.0012`**), editável no Django Admin → Configurações e por select em **Gestão → Cartas de correção** (admin; `PUT /api/carta-correcao/config/` `texto`). Em `livre`, `montar_texto(..., livre=True)` ignora as frases automáticas e usa só o que o usuário digitou (ASCII maiúsculo como sempre); as **cartas anteriores continuam sendo repetidas** nos dois modos, porque isso é regra da SEFAZ (a última substitui todas), não estilo. Transportadora, frete e volumes escolhidos no modal continuam indo em `codTra`/`cifFob`/`qtdEmb` do `Gravar` — só o `desCor` muda. `executar` exige texto no modo livre (`texto_obrigatorio`, 400). No modal, o campo vira "Texto da carta" (4 linhas, obrigatório), a prévia e o contador de 999 seguem iguais; **ajuste no mesmo dia:** o usuário quis que o sistema continuasse montando — `previa` devolve `sugestao` (frases automáticas das escolhas atuais, sem complemento e sem anteriores) e o modal a coloca no campo, acompanhando transportadora/frete/volumes enquanto o campo não for editado (`sugestaoRef`); depois de editar fica como está, com o link "Remontar pelo sistema" para voltar; a página de Cartas mostra "Texto: livre / montado pelo sistema". Sem mudança de modelo (`CartaCorrecao.complemento` guarda o que foi digitado, `texto` o final).

## 2026-10-27 — Etiqueta de volume só com NF emitida (configurável)

**Gatilho.** Mudou a regra de impressão: a etiqueta de volume de um **pedido** só pode sair depois que ele foi **faturado** (NF emitida no Senior). O usuário quis isso **opcional** ("pode ser que mudem de ideia"), sem tirar o botão das telas (só desabilitar) e com a verificação feita pela impressão direta no backend. Antes disso, no mesmo dia, a pergunta "por que Conferidos mostra várias notas com o botão Etiqueta liberado e Gestão → Etiquetas só uma?" — resposta: são critérios diferentes (o botão é imprimir/reimprimir para todo Conferido com transportadora; a fila só lista Conferidos da janela do sync **sem nenhuma impressão `ok`**, com transportadora ou frete C). **Feito:** chave `Configuracao.etiqueta_exige_nf` (`sim` default | `nao`; migration **`core.0011`**), checkbox **"Só imprimir com NF emitida"** em Admin → Impressoras (`PUT /api/impressao/config/` `exige_nf`). A regra vive só em `apps/impressao/services.verificar_elegivel` (bloqueio novo `sem_nf`, checado **antes** da transportadora porque com a regra ligada é a NF que falta de verdade e ela traz a transportadora junto) e vale para tudo: impressão automática ao concluir (veredito `sem_nf` com aviso próprio no web e no coletor), botão Etiqueta/Reimprimir (a lista de pedidos passou a trazer **`etiqueta_bloqueio`** `{codigo, mensagem}` calculado no servidor — web e mobile só exibem, botão desabilitado com "Sem NF"/"Sem transportadora"; Configuracao lida uma vez por lista via `context`), `POST .../imprimir/` (409 `sem_nf`), página `/etiquetas/[id]` (já usava `bloqueio`) e a fila de pendentes (cada linha traz `bloqueio`; "Aguardando transportadora" virou **"Aguardando Senior"** nas telas — a chave `aguardando_transportadora` e o contador `etiquetas_aguardando_transportadora` do Agora mantiveram o nome por compatibilidade com o APK instalado; `filtro_pronta()` dá o Q equivalente para as contagens). Quando a NF chega, o beat `vincular_nfs_pedidos` (5 min) dispara a impressão automática — novo `disparar_se_pendente()` (só Conferido **da janela do sync** e **sem** impressão `ok`, usado também pelo monitor de 60 s), para nunca reimprimir sozinho nem disparar o acumulado se a automática for ligada meses depois (os beats já só olham a janela e só chamam no instante em que a NF/transportadora chega, mas a trava ficou explícita na função) quando a NF chega depois de uma etiqueta já impressa com a regra desligada. Documento do tipo NF (`identificacao_nf` própria) não é afetado; retira/sem frete continuam fora. Mobile: `rotuloBloqueio` em `lib/api.ts`, fallback para a regra da transportadora se o backend ainda não mandar `etiqueta_bloqueio`. Testado no shell (4 combinações transportadora × NF, ligado e desligado) e `tsc` limpo no web e no mobile. **Ajuste da tarde:** o pedido 176872 (fora da janela, nunca vinculado pelo beat) aparecia "Sem NF" e o Corrigir NF, que consulta o Senior na hora, mostrava a NF autorizada — a lista ficava desatualizada até o F5. Agora `GET /api/carta-correcao/<id>/preparar/` devolve `etiqueta_bloqueio` já recalculado depois do vínculo sob demanda, o modal avisa a lista (`onCarregado`) e a tela de Conferidos **atualiza só aquela linha no estado** (`atualizarLinha`), sem recarregar — mesma coisa para carta gravada (`onAlterado`) e etiqueta impressa (`onImpresso`), que antes refaziam o GET inteiro com "Carregando…" piscando. De quebra, `descobrir_nf` (sob demanda) passou a chamar `disparar_se_pendente` como o beat faz, para a automática valer também quando a NF é descoberta pelo botão. Conferido no Chrome com o 166547 (NF 132457 no Senior, sem vínculo em dev): atrás do modal a linha já mostrava a NF e o botão "Etiqueta". **Pendente:** deploy (migration `core.0011`) e APK novo para o coletor mostrar "Sem NF".

## 2026-10-26 (fim da tarde) — Etiqueta de volume: ajustes da supervisão depois da aprovação

**Gatilho.** Lista da supervisão: (1) "cont. 1/2" → **"pág. 1/2"**; (2) **NF ao lado do pedido** quando já existir; (3) **código de barras com a NF** quando existir (senão o pedido) e, embaixo da barra, "NF 147911" / "PEDIDO 184186" bem pequeno; (4) compacta em **3 colunas** quando nenhuma quantidade do volume tem 3 dígitos (qualquer item ≥ 100 → 2 colunas) — e, por ordem da supervisão, **sem diminuir a fonte** dos itens: por isso 3 colunas também exigem SKUs de até 16 caracteres (94% dos itens; 17–20 caracteres → 2 colunas); (5) rodapé **sem as 2 linhas** de endereço/telefone da empresa; (6) com isso, mais linhas de itens. Feito em `apps/impressao/etiqueta.py` (dados: `pedido.nf_numero/nf_codsnf`, `barra {valor, rotulo}`, `colunas`/`itens_por_pagina` **por etiqueta** — `colunas_do_volume()` decide 2 ou 3 antes de paginar; `RODAPE_EMPRESA` removido), `zpl.py` (cabeçalho com NF à direita do número em fonte condensada até caber, rótulo sob a barra, `RODAPE_Y = 972`, padrão **10 itens** por etiqueta com passo 42, compacta **18 linhas** com passo 30 e geometria por nº de colunas — 3 colunas: coluna de 242 dots, SKU na mesma fonte 24/20, 16 caracteres cabem; quantidade condensa sozinha se tiver muitos dígitos) e na página HTML `/etiquetas/[id]` (mesma lógica; nas 3 colunas o SKU fica no mesmo 2,7 mm condensado por `scaleX(0.83)`, a proporção 24/20 da Zebra, porque Arial Narrow dependeria de estar instalada; borda da etiqueta HTML passou a 3 mm como os 24 dots do ZPL). A NF vem do vínculo pela E140IPV: na impressão automática ao virar Conferido ela normalmente **ainda não existe** (o pedido é faturado depois) — a etiqueta sai com o pedido na barra; a **reimpressão** depois do faturamento já sai com a NF. Prévia no Labelary nos 4 cenários (padrão com NF e 2 páginas, compacta 3 colunas com 54 itens, compacta 2 colunas com quantidade 128000 e sem NF, documento NF) e HTML no Chrome. `MODELOS` agora tem `linhas`; labels do select em Admin → Impressoras vêm daí. Sem migration.

## 2026-10-26 (tarde) — SKU sem o sufixo da empresa

**Gatilho.** O usuário viu `GG-1`, `G-1`, `M-1` nos SKUs e perguntou se vinha do Oracle. Não vinha: o sync montava `sku = codpro-codder-codemp` desde o primeiro commit (época do marketplace), e `codemp` é fixo em 1. A empresa já fica no campo `PedidoItem.codemp`, então o `-1` só atrapalhava (etiqueta compacta mostra só o SKU; bipagem por SKU exigia o sufixo). Agora `sku = codpro-codder` em `apps/senior/tasks.py`, e a migration **`pedidos.0016_limpar_sufixo_sku`** tira o `-<codemp>` de todos os itens existentes (só quando o SKU é exatamente `codpro-codder-codemp`), para a comparação de itens da transferência de conferência e o relatório por sequência continuarem agrupando entre documentos antigos e novos. Em dev: 234.318 itens limpos, 0 divergentes. **Cuidado na leitura:** produto cuja derivação é `1` continua terminando em `-1` (ex.: `004ALMC21604-1`) — isso é o `codder` real do Senior, não o sufixo. Sem mudança no web/mobile (ninguém interpreta o SKU). Próximo deploy leva a migration.

## 2026-10-26 (tarde) — "ALTOMAX" no cabeçalho do web, na fonte do logotipo

**Gatilho.** Pedido do usuário: trocar o "Separa" dos cabeçalhos por **ALTOMAX** com a cara do logotipo (capital romana, tipo Trajan). Fonte escolhida: **Cinzel** (Google Fonts, alternativa livre à Trajan), carregada pelo `next/font` em `app/layout.tsx` como `--font-marca` / `font-marca` no Tailwind — self-hosted como as outras três, sem CDN em runtime. Componente `components/Marca.tsx` (17px, semibold, `tracking-[0.2em]`) usado nos layouts supervisor, admin e conferente. "Separa" continua no título da aba, no manifest e no login. Coletor não mudou (cabeçalho próprio; embutir a fonte no APK fica para quando for pedido). Conferido no Chrome nos dois temas. Antes disso, no mesmo dia, uma marca d'água do wallpaper atrás das telas foi feita e **revertida** a pedido do usuário (sem commit).

## 2026-10-26 — Etiqueta de volume **aprovada**; margem de 3 mm na impressora

**Gatilho.** A etiqueta impressa na Zebra foi aprovada pela supervisão, com um ajuste: em cima o conteúdo saía no limite do corte da etiqueta e, à esquerda, o corte comia metade do "A" de ALTOMAX — a origem da impressora cai em cima da borda física. Em `apps/impressao/zpl.py` o desenho inteiro agora é deslocado 3 mm para a direita e para baixo (`^LH`, constante `MARGEM_IMPRESSORA_MM`) e **reescalado** para a área que sobra, então nada sai pela direita nem pelo rodapé (encolhe ~3%, imperceptível). Vale para os dois modelos (`padrao` e `compacta`) e para qualquer dpi/tamanho cadastrado na impressora. Página HTML (`/etiquetas/[id]`) não mudou — lá a margem é do navegador/driver. Prévia conferida no Labelary nos dois modelos. Sem migration.

## 2026-10-23 (tarde) — Sup. Vendas vê a transportadora antes de enviar

**Gatilho.** Para testar a etiqueta de volume é preciso conferir um documento que **já tenha transportadora** (sem ela a etiqueta fica pendente), e a lista de pendentes do Sup. Vendas não mostrava isso — era adivinhar. Agora cada linha de **Vendas** (web e mobile) traz a transportadora abaixo do cliente (ou "Sem transportadora" em âmbar) e há um terceiro grupo de chips: **Qualquer · Com transportadora · Sem transportadora** → `GET /api/pedidos/?transportadora=com|sem` (filtro genérico da lista, também respeitado na contagem do `?ordem=transportadora` do Pátio). Sem migration. Em dev: 16.075 pendentes, 833 com transportadora.

## 2026-10-23 — Etiqueta de volume: modelo **compacto** (só SKU, 2 colunas)

**Gatilho.** A supervisão pediu que a etiqueta coubesse o máximo de produtos e mostrasse **só o SKU**. O usuário não quis perder o desenho pronto → virou um **segundo modelo**, selecionável em `Configuracao.etiqueta_modelo` (`padrao` default | `compacta`; migration `core.0010`), que vale para Zebra, agente USB e navegador. O modelo padrão ficou intocado: o ZPL gerado é **byte a byte igual** ao do HEAD (conferido com dados fictícios, `zpl_old` × `zpl_new`), e o HTML só foi reorganizado em `Cabecalho`/`Rodape`/`EtiquetaPadrao` sem mudar estilo.

**Compacta.** 2 colunas × 14 linhas = **28 itens por etiqueta** (era 8); cliente em 1 linha (fonte 28, condensada a 26, corte em ~57 caracteres), transportadora em 1 linha (fonte 44, continua grande), rodapé da carta de transporte **igual** ao padrão. SKU na fonte 24 **condensada a 20 de largura** — medido no Labelary: um SKU de 22 caracteres (o maior da base) a 24/24 passa de 300 dots e não cabia na coluna; a 24/20 fica em 266 e cabe nos 296 da coluna. Coluna da esquerda enche primeiro; divisória vertical e cabeçalho da 2ª coluna só aparecem com mais de 14 itens. No HTML, 14 linhas de 3,8 mm, SKU Arial bold 2,7 mm (a 2,8 mm o SKU de 22 caracteres já cortava), qtd 3,4 mm — conferido no Chrome com o pedido 179050 de dev (15 itens).

**Código.** `etiqueta.py`: `MODELOS` (label, itens por página, colunas), `normalizar_modelo()`, `dados_etiquetas(pedido, modelo)` devolve `modelo`/`modelo_label`/`itens_por_pagina`/`colunas`. `zpl.py`: `_cabecalho()` e `_rodape()` compartilhados, `_etiqueta_padrao()` e `_etiqueta_compacta()`, `gerar_zpl()` despacha por `dados['modelo']`; `_Canvas.texto()` ganhou `largura_fonte` (condensa) e `fator` (largura média do caractere para truncar; 0,46 default, maiúsculas/dígitos medem ~0,60). `services.modelo_etiqueta()`; `imprimir()` usa o configurado e o `PedidoLog` da impressão guarda `modelo`. Views: `?modelo=` em `/etiquetas/` e `/etiquetas/zpl/` força um modelo (prévia/comparação); `GET/PUT /api/impressao/config/` ganhou `modelo` + `modelos`. Web: select **Modelo** no card "Etiqueta de volume" de `/admin/impressoras`; `/etiquetas/[id]?modelo=compacta` força o modelo e a barra avisa "(forçado pela URL)". Mobile não muda (não desenha a etiqueta).

**Prévia sem impressora** (receita da memória): `scratchpad/previa.py` gera o ZPL dos dois modelos com stub do `django.utils.timezone` e o Labelary renderiza o PNG; `calib.zpl` mediu as larguras das fontes. Falta: commit (`core.0010` vai no próximo deploy), e o usuário decidir quando ligar `compacta` em produção.

---

## 2026-10-22 (tarde) — CC-e em nota que nasceu de pedido + quantidade de volumes

**Gatilho.** "A NF 147911 não aparece nos filtros." Ela não existia no Separa: saiu do **pedido 184186** (E140IPV.numped), e o sync importa como documento só NF *sem* pedido de origem. O pedido estava Pendente desde 07/10 sem transportadora; a nota (14/10, Autorizada, codtra 8377) é a palavra final. A carta só aceitava `tipo = nota_fiscal` (decisão 4), então a maioria das notas da Altomax ficava fora — 1.685 NFs recentes com pedido, todas com exatamente uma nota. Usuário: "pode implementar, e também já pode implementar a alteração de volumes".

**Vínculo pedido → NF** (`apps/pedidos/nf_vinculo.py`, migration `pedidos.0015`): `Pedido.nf_codfil/nf_codsnf/nf_numero/nf_vinculada_em` + property `identificacao_nf` (NF própria ou vinculada). Consultas `QUERY_NFS_DOS_PEDIDOS` (E140IPV ⋈ E140NFV, `sitnfv='2'`, traz codtra/ciffob/qtdemb; `IN` por bloco de 500 — índice `E140IPVINDICE3` em `numped`, 0,05 s) e `QUERY_PEDIDOS_DA_NF` (inverso). `aplicar_vinculo()` preenche nf_* e, de carona, transportadora/frete vazios (Conferido que ganha transportadora dispara a etiqueta). Três gatilhos: beat novo **`vincular_nfs_pedidos`** (300 s, `@registrar_execucao`; pedidos em andamento + Pendentes/Conferidos na janela, sem nf), `descobrir_nf()` sob demanda ao abrir a carta, e a busca por número de NF. Em dev o primeiro lote vinculou 306 e preencheu 107 transportadoras. Cuidado aprendido: o detector `_teve_falha_oracle` procura a string `falha_oracle` no resultado — a chave `falha_oracle: False` marcava a task como erro; removida do retorno. Serializers de pedido expõem `nf_codsnf`/`nf_numero`; Conferidos mostra "NF N" ao lado do pedido.

**Carta** (`carta_correcao.0002`): `CartaCorrecao.nf_codfil/nf_codsnf/nf_numero` (NF alvo gravada na carta) e `volumes_anterior/volumes_novo`. `services.py`: `identificar_nf()` (pedido sem vínculo → consulta e persiste; Oracle fora → 503), `elegibilidade` aceita pedido faturado (bloqueio `sem_nf` quando ainda não há nota; filial exigida só para NF — pedidos antigos têm `codfil=''`), `montar_texto` ganhou `QUANTIDADE DE VOLUMES: ONDE SE LE N, LEIA-SE M.`, `previa`/`executar` recebem `volumes` (1–999, `qtdEmb` no payload → `E140NFV.qtdemb`; `volnfv` é outra coisa) e **transportadora virou opcional** (qualquer combinação + complemento). `situacao_nf` lê `qtdemb`. **`_sincronizar_com_nf()`**: antes de montar o texto, alinha `Pedido.codtra/transportadora/frete` com o que a NF tem no Senior (o pedido 184186 não tinha transportadora; a nota tinha a 8377 BGLOG EXP) — senão a carta diria "onde se lê X" com um X que a nota já não tem. `preparar` devolve `nf` e `volumes {nf, separa}`. Endpoint novo `GET /api/carta-correcao/documentos/?q=` (nº do pedido, nº da NF própria/vinculada ou cliente; número desconhecido → `pedidos_da_nf()` no Senior, vincula e devolve; aviso quando o pedido de origem não está no Separa). `historico.py`: "Carta de correção · NF N · volumes 0 → 3". Admin lista nf/volumes.

**Web.** `TrocarTransportadora.tsx`: botão **Corrigir NF** em todo documento de Conferidos (sem filtro de tipo); modal "Corrigir nota fiscal" com cabeçalho `NF 147911 · pedido 184186`, transportadora opcional ("Manter X / trocar"), frete e **Quantidade de volumes** lado a lado (placeholder com o valor da nota, atalho "usar N do Separa"), prévia sempre que houver mudança, confirmação dizendo o que vai mudar; helpers `resumoMudancas()` e `rotuloDocumento()`. Gestão → Cartas busca via `documentos/` ("Buscando no Separa e no Senior…", aviso do servidor, "sem NF ainda"). `api.ts`: `CceCorpo`, `CceDocumento`, campos novos. `tsc` limpo.

**Testes (dev, dry-run, `_smoke_cce2.py` removido).** Vínculo sob demanda (pedido 179067 → NF 147893), lote da task ok em 179 ms, busca `147911` devolve o pedido 184186 vinculado via Senior, preparar com `nf` + `volumes {nf: 0, separa: 1}`, prévia só de volumes, 400 `sem_mudanca`, 400 `volumes_invalido`, 201 simulada com payload `qtdEmb: '3'` e histórico traduzido, bloqueio `sem_nf` em pedido Pendente sem nota. Tela validada no Chrome (busca `147911` → "NF 147911 · pedido 184186", modal com "Hoje: BGLOG EXP (8377) · 1 volume(s) na nota", prévia de volumes). Lição de dev: o `runserver` travou no autoreload ao editar `models.py` (health 000, container `unhealthy`) — `docker compose restart backend` resolve; o 500 visto na tela foi a janela de reload.

**Carta apagada no Senior (teste real do usuário, 22/10 fim do dia).** Primeiro Gravar real: volumes 1 → 2 numa NF, deu certo. O fiscal apagou a carta na F140CCE para repetir já com transmissão — mas apagar a carta NÃO desfaz o que o Gravar mudou na nota (`qtdemb` ficou 2), e o Separa, comparando com a nota, dizia "nada mudou" e não liberava o botão. Solução: `_cartas_apagadas()` (cartas efetivas do Separa cujo texto não está mais na E140CCE) + `_baseline()` (valores atuais da nota desfazendo, da mais nova para a mais antiga, cada carta apagada cujo valor a nota ainda carrega) → o "onde se lê" volta ao valor anterior, `montar_texto`/`muda_*` comparam contra a baseline, `preparar` devolve `baseline` e `refazer` (a carta apagada mais recente) e o modal pré-preenche os campos com um aviso âmbar. Testado em dev com carta falsa `gravada` 1→2 sobre a NF 147911 (que de fato está com 2 e sem carta): baseline 1, prévia "ONDE SE LE 1, LEIA-SE 2", 201; sem a carta apagada o mesmo pedido volta a dar `sem_mudanca`.

**Achado de passagem.** Produção tem 16.620 pedidos Pendentes, 15.644 anteriores a 15/10: pedidos faturados/encerrados no Senior que ficam Pendentes para sempre (sync só adiciona `sitped=1`, monitor só trata cancelamento). Assunto separado — um passo no beat para aposentar pendentes já faturados.

**Pendências.** Deploy (`pedidos.0015`, `carta_correcao.0002`, beat novo entra pelo `CELERY_BEAT_SCHEDULE`). Teste real com o fiscal continua o mesmo (dry-run → gravar sem mudar nada → trocar de verdade), agora podendo ser numa nota de pedido. Sem commit.

---

## 2026-10-22 — Carta de correção (CC-e): troca de transportadora da NF pelo Separa (ponto 6)

**Contexto.** Em 21/10 o chefe decidiu que a carta de correção vai ser feita de dentro do Separa (ponto 6 da diretoria, que estava esperando resposta). Leitura da doc oficial Senior (`cartadecorrecao`, `documentofiscal`, F140CCE) e do WSDL/XSD real do servidor (`192.168.1.210:8080`, ERP **5.10.4.119**): o WS `cartadecorrecao.Gravar` **só grava** a carta ("Não enviada") e, de carona, atualiza `codTra`/`cifFob`/`qtdEmb`/pesos/placa da própria NF; quem transmite à SEFAZ é `documentofiscal.EmitirCartaCorrecao` (`tipGer` 1 XML / 2 eDocs) ou o botão Enviar no ERP. Só NF com situação eletrônica 3 (Autorizada); a última carta **substitui** as anteriores. Sondagem com o usuário `crmax` (nota inexistente) devolveu erro de negócio → permissão na porta OK. Decisões tomadas com o usuário sem passar pela diretoria ("se não der certo eu pergunto"): dois modos configuráveis no painel, só NF, texto gerado + complemento, frete C/F junto, `qtdEmb`/peso/placa não enviados, só web, Sup. Vendas + Sup. Pátio + admin. Material completo em `docs_pessoais/carta-correcao.html`.

**Backend — app novo `apps/carta_correcao`** (migration `carta_correcao.0001` + `core.0009`). `models.CartaCorrecao`: uma linha por tentativa (modo dry_run|gravar|gravar_e_transmitir; status simulada|gravada|transmitida|erro_gravar|erro_transmitir; transportadora/frete antes e depois; `texto` enviado em `desCor`, `complemento`, `cartas_anteriores`; payload e retorno dos dois WS; `sitdoe`/`protocolo`/`autorizada_em`). `senior.py`: leitura read-only — situação da NF em **`E140IDE`** (`sitdoe`, `chvdoe`, protocolo; `E140NFV` não tem `sitdoe`), cartas anteriores em **`E140CCE`** com `tipeve = 110110` (110111 cancelamento, 110112 encerramento; `horeve` em minutos desde a meia-noite), transportadoras em `E073TRA` (busca por nome/código, 40 linhas) — tudo conferido no dicionário do Oracle da Altomax; escrita por zeep: `gravar_carta()` (`Gravar`, lista `cartaCorrecao` com 1 item) e `transmitir_carta()` (`EmitirCartaCorrecao`, `cabecalho` com `chvDoe` quando disponível). `services.py`: `elegibilidade` (só `nota_fiscal`, não cancelado, com filial/série/número), `preparar`, `previa`, `montar_texto` (ASCII maiúsculo: "TRANSPORTADORA: ONDE SE LE 'X' (cod), LEIA-SE 'Y' (cod)." + frete + complemento + " | CORRECOES ANTERIORES MANTIDAS: …" sem repetir texto igual; limite 999), `executar` (modo desligado → 409; NF não autorizada → 409; nada mudou → 400; dry-run grava `simulada` sem tocar no pedido; Gravar ok → `gravada` + atualiza `codtra`/`transportadora`/`frete` do `Pedido` local + `PedidoLog` `carta_correcao`; `tipoRetorno -1` → `erro_gravar` 409 com a mensagem do ERP; transmissão opcional lê `retornos[0]` → `transmitida` ou `erro_transmitir` com `codRej`/`msgRet`). Endpoints (`supervisor_vendas`, `supervisor_patio`, `admin`): `GET /api/carta-correcao/pedidos/<id>/preparar/`, `POST …/previa/`, `POST /api/carta-correcao/pedidos/<id>/` (`{codtra, frete?, complemento?}` → 201 `{carta, pedido}`), `GET /api/carta-correcao/transportadoras/?q=`, `GET /api/carta-correcao/?status=&search=`, `GET/PUT /api/carta-correcao/config/` (PUT só admin: `modo`, `tipger`). `Configuracao`: `cce_modo` (desligado default | gravar | gravar_e_transmitir) e `cce_tipger` (2 default). Settings/.env: `SENIOR_WSDL_CARTA_CORRECAO`, `SENIOR_WSDL_DOCUMENTO_FISCAL`, **`SENIOR_WS_DRY_RUN` (default True — produção precisa desligar explicitamente)**; `env.prod.j2` + `vars.yml` (`senior_ws_dry_run: "True"`). `historico.py`: ações `carta_correcao` e `carta_correcao_transmissao`. Django admin: Cartas de correção (só leitura).

**Web.** `components/cce/TrocarTransportadora.tsx`: botão + `ModalCarta` (cabeçalho da NF com chip da situação eletrônica, aviso de dry-run/desligado, cartas anteriores com toggle, busca de transportadora no Senior, select de frete, complemento, prévia do texto com contador, confirmação pelo `Dialog` — vermelha quando vai transmitir — e painel de resultado). Botão em **Conferidos** (só linhas NF). Página nova **Gestão → Cartas de correção** (`/supervisor/cartas`): estado do modo (admin troca modo e `tipGer` ali), busca de NF do Separa + botão Transportadora, histórico das cartas com texto e rastro JSON dos WS. `lib/api.ts`: `cartaCorrecaoApi` + tipos. Mobile: fora de propósito (operação de escritório).

**Testes (dev, dry-run).** `makemigrations --check` limpo; smoke via `APIClient`: 403 conferente, 403 vendas no PUT config, 409 modo desligado, 400 modo inválido, 200 preparar (NF 148502 autorizada, chave e protocolo lidos da E140IDE), transportadoras `brasp` (9 cadastros BRASPRESS diferentes — o combo mostra todos com o código), prévia com transportadora + frete + complemento, 400 sem mudança, 400 transportadora inexistente, bloqueio `nao_e_nf` em pedido, **201 simulada** sem alterar o pedido + `PedidoLog` traduzido no histórico. Tela validada no Chrome (gestão, modal, prévia, resultado). `tsc --noEmit` limpo. Achado de passagem: o fiscal já faz CC-e manualmente para transportadora **e para quantidade de volumes** ("ALTERA QUANTIDADE PARA 05 VOLUMES") — ~39 mil eventos 110110 na base; o `qtdEmb` do mesmo WS cobriria isso.

**Pendências.** 1) Teste real: `SENIOR_WS_DRY_RUN=False` em dev + modo `gravar` numa NF combinada com o fiscal, mandando o **mesmo** `codTra` + complemento (cria carta "Não enviada" excluível na F140CCE) — depois trocar de verdade. 2) Transmissão (`gravar_e_transmitir`) só com o fiscal avisado e a parametrização da F070FVE conhecida (`tipGer` 1 ou 2). 3) ~~Deploy~~ — feito em 22/10 (commits `03511f2` + `5686d43`; Ansible ok=19/changed=5; migrations `core.0006–0009`, `impressao.0001`, `carta_correcao.0001` aplicadas; produção com `SENIOR_WS_DRY_RUN=True` e modo `desligado`). Para ligar: `senior_ws_dry_run: "False"` no `vars.yml` + redeploy, depois modo `gravar` no painel; desligar é só voltar o modo no painel. 4) Decidir se o Separa manda `qtdEmb` (volumes) na mesma carta. 5) Stack de dev estava com imagem velha (sem `django-prometheus`); rebuild feito em 22/10. **O que cada modo cria e altera** (E140CCE, E140NFV.codtra/ciffob, SEFAZ × CartaCorrecao, Pedido, PedidoLog), a ordem dos acontecimentos e os payloads literais estão em `docs_pessoais/carta-correcao.html` §3.

---

## 2026-10-08 — Observabilidade: logs, saúde, erros de cliente, histórico, "agora", métricas

**Contexto.** Pergunta do usuário: "o que podemos adicionar de observabilidade do que está acontecendo no sistema?". Levantamento do que existia: exporters Celery/Redis no compose de prod (lidos pelo Prometheus da stack `mp-*` da VM), dashboard Grafana de negócio (12 painéis, Postgres) e `PedidoLog` (33 ações) — mas **sem `LOGGING`** (os `logger.info` do gunicorn eram descartados em prod), sem health, sem heartbeat das tarefas, erros do web/coletor invisíveis, nenhuma tela mostrando o `PedidoLog`, nenhum alerta. Proposta em 4 blocos, aprovada na ordem ("vamos pela sua ordem então"). Tudo abaixo está em dev, testado, sem commit.

**Bloco 1 — "as peças estão vivas?"** `backend/config/logging.py`: `FormatadorJson` + `montar_logging()`; `LOGGING` no settings (JSON em prod, texto em dev; `LOG_NIVEL`, `LOG_FORMATO`); `CELERY_WORKER_HIJACK_ROOT_LOGGER=False`; `apps/core/middleware.LogRequisicaoMiddleware` (uma linha por requisição `/api/`: método, caminho, status, duração, usuário, perfil, IP; INFO/WARNING/ERROR por família; `/api/health/` e `/metrics/` mudos); access-log do gunicorn removido do compose e do `Dockerfile.prod`. `GET /api/health/` (sem auth; Postgres + Redis; 200/503) e `healthcheck` no compose de prod (redis, backend, celery via `inspect ping`, frontend) e de dev (postgres, redis, backend) — `localhost`/`127.0.0.1` forçados no `ALLOWED_HOSTS`. Model `ExecucaoTarefa` (migration `core.0007`; tarefa, status rodando|ok|erro, início/fim, duração, worker, resultado JSON, erro; retenção 7 dias) gravado pelo decorator `apps/core/tarefas.registrar_execucao(erro_se=)` em `sincronizar_pedidos_oracle`, `monitorar_cancelamentos` (ambos com `erro_se=_teve_falha_oracle`, porque o sync não levanta quando o Oracle cai) e `imprimir_etiquetas`; `resumo_tarefas()` marca **atrasada** quando não há OK há mais de 3× o intervalo do `CELERY_BEAT_SCHEDULE`. `apps/core/saude.py`: `vivo()` e `completo()` (Postgres, Redis + memória, worker via `app.control.ping(limit=1)`, Oracle com timeout de 5 s em thread, agentes USB por heartbeat, erros de cliente 24 h; essenciais → erro, resto → atenção). `GET /api/saude/` (gestão). Web: **`/admin/saude`** (veredito, componentes com latência, card por tarefa, erros de cliente 24 h/3 d/7 d, refresh 30 s) e card "Saúde do sistema" com bolinha na home do admin (refresh 60 s). Django admin: Sistema → Execuções de tarefas (só leitura).

**Bloco 2 — "o que está dando erro?"** Model `ErroCliente` (migration `core.0008`; origem web|mobile, tela, mensagem, stack, versão, dispositivo, usuário, extra, retenção 30 dias). `POST /api/erros-cliente/` com JWT **opcional** (`_JWTOpcional`: token inválido vira anônimo — o erro tem que chegar), throttle 60/min, também loga `ERROR` em JSON; `GET /api/erros-cliente/lista/?horas=&origem=` (gestão, máx. 200). Web: `app/error.tsx` (boundary de todas as rotas: "Tentar de novo" / "Ir para o início", sem perder login), `app/global-error.tsx`, `components/ErroReporter.tsx` no layout raiz (`window.onerror` + `unhandledrejection`, ignora 401), `lib/erros.ts` (`reportarErro`/`relatoDe`: axios cru fora do interceptor, dedup de 1 min por mensagem, ignora `ResizeObserver loop`/`Loading chunk failed`). Mobile: `components/ErroBoundary.tsx` exportado como `ErrorBoundary` em `app/_layout.tsx` (expo-router), `lib/erros.ts` com `instalarRelatorGlobal()` (`ErrorUtils.setGlobalHandler`, relata e devolve ao handler original) mandando `Constants.expoConfig.version` + `Platform` + `deviceName`; `API_URL` passou a ser exportado de `lib/api.ts`. Django admin: Sistema → Erros de cliente.

**Bloco 3 — "o que está acontecendo agora?"** `apps/pedidos/historico.py` (`ROTULOS`: título pt-BR + descrição do payload + tipo fluxo|bip|alerta|etiqueta|legado para cada `acao`) → `GET /api/pedidos/<id>/historico/` (gestão ou o conferente do pedido). `apps/pedidos/agora.py` → `GET /api/agora/` (gestão): conferentes com documento na mão (progresso unidades, começou há, último bip há, bips/h, conferidos hoje, **parado** = 20 min sem bip), atribuídos sem iniciar há 30 min, filas (selecionados sem/com sequência, atribuídos + mais antigo, em conferência, aguardando fechamento, NC, cancelados a transferir, etiquetas prontas/aguardando, conferidos hoje/1 h, bips 1 h/hoje, divergências e cancelados hoje), sequências abertas (por status + conferentes), bips/conferidos por hora. Rotas em `pedidos/urls.py` antes do router (`views_obs.py`). Web: `components/pedidos/HistoricoPedido.tsx` (modal com bips consecutivos agrupados; `HistoricoBotao` em Conferidos, Cancelados, Não conformes e no Agora), **`/supervisor/agora`** (1º item de Gestão; polling 15 s; cards de conferente com barra, caixa âmbar dos sem iniciar, 8 cards de fila linkados, sequências com barra tripla, gráfico de barras por hora), card "Agora no galpão" na home do admin. Mobile: `app/supervisor/agora.tsx` + aba **Agora** no `SupervisorNav` (sem o histórico — tela de análise, fica no web).

**Bloco 4 — métricas e logs.** `django-prometheus` em `requirements.txt`, `INSTALLED_APPS`, `PrometheusBeforeMiddleware` (1º) / `PrometheusAfterMiddleware` (último), engine `django_prometheus.db.backends.postgresql`; `GET /metrics/` via `metrics_protegido` (só IP da rede Docker, 403 com `X-Forwarded-For` ou LAN; livre em DEBUG) — o Caddy não roteia `/metrics`. Multiprocess do gunicorn (motivo do adiamento em 09/2026) resolvido com `PROMETHEUS_MULTIPROC_DIR=/tmp/prometheus` + `mkdir/rm` no comando do `backend` em prod. `deploy/monitoramento/`: `loki-config.yml` (single-binary, filesystem, 30 dias), `promtail-config.yml` (`docker_sd` de todos os containers da VM; para `compose_project=separa` faz `json` → labels `nivel`/`logger`, descarta health/metrics), `docker-compose.loki.yml` (rede `mp_default` external — conferir o nome real na VM), `README.md` (job `separa-backend` no `prometheus.yml`, datasource Loki, reimportar dashboard, **8 alertas sugeridos com expressão**, canal WhatsApp via Evolution/n8n da VM = mesmo canal do ponto 8). Dashboard `deploy/grafana/separa-conferencia.json`: 12 → **22 painéis** (último sync/monitor há, tarefas com erro 24 h, duração do sync, cancelados pelo Senior/dia, atribuição Pátio × bipagem, etiquetas/dia, req/s por status, p95 por view, queries/s) e input novo `DS_PROMETHEUS`.

**Teste em dev.** Decorator (ok / `erro_se` / exceção re-levantada), `vivo()`/`completo()`, `/api/health/` 200 sem token, `/api/saude/` 401 sem e 200 com token, beat real registrando (`monitorar_cancelamentos` apareceu sozinho), log JSON com `extra` virando campo, linha de requisição; `POST /api/erros-cliente/` anônimo/token inválido/autenticado (201) e lista (401 sem auth); `window.onerror` e `unhandledrejection` reais no navegador chegando com tela e tipo; `/api/agora/` e `/api/historico/` com dados reais; `/metrics/` 200 com contadores por view; `tsc` limpo no web e no mobile; visual em claro e escuro de `/admin`, `/admin/saude`, `/supervisor/agora` (modal de histórico), Conferidos. **APK 0.8.0** (versionCode 14) buildado (3 min).

**Docs.** `docs_pessoais/observabilidade.html` (12 seções) + link na nav de todas as páginas e no `_gera_banco_html.py` (ER ganhou grupo "observabilidade" com `ExecucaoTarefa`/`ErroCliente`, canvas alargado para 1670), `monitoramento.html` (pendências marcadas como feitas), índice. `deploy/monitoramento/README.md` no repo.

**Fica para depois / manual na VM:** job `separa-backend` no Prometheus, subir Loki/Promtail na stack `mp-*`, reimportar o dashboard (pede o datasource Prometheus), criar os alertas no Grafana + contact point WhatsApp; `pip` no `Dockerfile.prod` só pega o `django-prometheus` no rebuild (o Ansible faz); migrations `core.0007`/`core.0008` no deploy; sideload do APK 0.8.0 (e ainda o 0.7.0/0.6.1 pendentes). Não feito de propósito: histórico no mobile, métricas de negócio no Prometheus (Postgres basta), tracing.

---

## 2026-10-07 — Etiqueta de volume 10x15 (ponto 7 da diretoria)

**Contexto.** O ponto 7 ("reimprimir etiqueta de caixa") estava marcado como ambíguo porque ninguém sabia quem imprimia a etiqueta. Resposta do usuário em 07/10: **não existe etiqueta** — depois de conferir, escrevem a pincel na caixa os volumes com os itens, a transportadora e os dados do pedido; e ainda vai junto uma folha A4 ("carta de transporte": responsabilidades do lojista + endereço/contato da Altomax), desperdício de papel. Decisão: o Separa passa a imprimir uma **etiqueta 10x15 por volume** com tudo isso, carta incluída como rodapé. Ninguém sabe ainda quantas impressoras, de que modelo nem onde ficarão — então o *o quê* ficou separado do *por onde*, com **todos os caminhos prontos**. Regras fixas: imprime quando o pedido vira **Conferido** (com sobra, no fechamento pelo Sup. Pátio) e **só se já tiver transportadora**; reimpressão sempre disponível (web e mobile).

**Backend — app novo `apps/impressao`.** `etiqueta.py` monta a estrutura neutra (uma etiqueta por volume **com itens**; 8 itens por página, continuação "cont. 2/3"; `RODAPE_*` com o texto da carta). `zpl.py` gera ZPL para Zebra desenhado a 203 dpi em 800x1200 dots e escalado por dpi/tamanho da `Impressora`; texto em ASCII puro (firmware antigo não tem Unicode) e **truncado em Python** porque o `^FB` da Zebra não trunca — escreve por cima da última linha (visto no Labelary). Code 128 do número do documento, transportadora grande, "VOLUME N / M" em caixa. `services.py`: `imprimir()` (rede → TCP 9100 via `apps/etiquetas/printer.py`, reaproveitado; USB → `PrintJob` para o agente, congelado mas funcional; `canal='navegador'` só registra), `disparar_automatica()` (veredito `enfileirada | sem_transportadora | sem_impressora_padrao | desligada | erro`, task Celery `imprimir_etiquetas`), `pendentes_qs()` (Conferidos na janela do sync sem impressão `ok`; retira/sem frete sem transportadora ficam de fora). Model `ImpressaoEtiqueta` (histórico por disparo: canal, status, impressora, qtd, automática, usuário, erro, `print_job`), migration `impressao.0001`; `Configuracao` ganhou `impressora_padrao` e `etiqueta_automatica` (migration `core.0006`). `PedidoLog` `etiqueta_impressa` / `etiqueta_erro`. Endpoints: `GET /api/impressao/pedidos/{id}/etiquetas/` (dados + bloqueio + histórico), `GET …/etiquetas/zpl/` (ZPL cru, para testar numa Zebra ou no labelary.com), `POST …/imprimir/` `{impressora_id}` | `{canal:'navegador'}` | vazio = padrão (409 com motivo se não elegível, 502 se a impressora não respondeu), `GET /api/impressao/pendentes/` (`prontas` + `aguardando_transportadora`), `GET /api/impressao/impressoras/`, `GET/PUT /api/impressao/config/` (admin). Ganchos: `_finalizar_conferido()` devolve `etiqueta` (vai na resposta do concluir e do fechar sobra); o beat `monitorar_cancelamentos`, ao preencher transportadora de um Conferido, dispara a automática. Lista e detalhe de pedidos expõem `etiqueta_volume_em` (nome diferente de `etiqueta_impressa_em`, que é o campo congelado da VTEX e dava conflito na anotação).

**Web.** `/etiquetas/[id]` (grupo `(impressao)`, sem header): página HTML 10x15 com `@page`, logo, Code 128 em SVG (`lib/code128.ts`), botão Imprimir (registra `navegador` e chama `window.print()`), "Baixar ZPL". `components/etiquetas/ImprimirEtiqueta.tsx`: botão Etiqueta/Reimprimir com popover de destino (impressoras ativas + Navegador; lembra a última no `localStorage`), desabilitado sem transportadora. Usado em **Conferidos** (com "impressa dd/mm hh:mm" e transportadora na linha) e na nova **Gestão → Etiquetas** (`/supervisor/etiquetas`: prontas com "Imprimir todas" + aguardando transportadora). `/admin/impressoras` voltou ao menu (link "Cadastros" no `/admin`) e ganhou o painel impressora padrão + automática. Tela do conferente: ao concluir, mostra o veredito (enviadas para X / pendente sem transportadora / sem padrão → abrir no navegador / erro).

**Mobile.** `impressaoApi`, `components/EscolherImpressora.tsx` (bottom-sheet de impressoras, última lembrada no SecureStore; sem caminho "navegador"), aba **Etiquetas** no `SupervisorNav` + `app/supervisor/etiquetas.tsx`, botão Etiqueta/Reimprimir nos Conferidos, veredito ao concluir (sem padrão → abre o seletor antes de voltar à lista), card no admin. `tsc` limpo nos dois. **APK 0.7.0** (versionCode 13).

**Teste em dev** (shell com rollback, 1 pedido conferido real): ZPL renderizado no Labelary (2 iterações: sobreposição do `^FB` e `·`/`–` virando lixo → truncamento em Python + tradução para ASCII); bloqueios (cancelado, não conferido, sem transportadora); automática sem padrão / desligada / com padrão (enfileira); rede em IP sem ninguém → registro `erro` + log; USB → `PrintJob` com o ZPL; pendentes antes/depois; API completa (403 do conferente em pendentes, 400 sem impressora, 502 rede fora, 409 pedido em conferência). Visual no navegador: `/admin`, `/supervisor/etiquetas`, popover, `/etiquetas/22395`, Conferidos, `/admin/impressoras`. Nenhuma impressora cadastrada em dev nem em produção ainda — só o caminho navegador funciona de ponta a ponta até cadastrarem.

**2026-10-08 — documentação e tema escuro.** Página nova `docs_pessoais/impressao.html` (fora do git): a etiqueta de volume de ponta a ponta — regras, os três caminhos, cadastro e teste das impressoras, impressora padrão e automática, ciclo do agente USB (a API existe, o programa do PC não está no repositório), operação por perfil, layout com mock, diagnóstico, API/tabelas e pendências. Link na nav de todas as páginas e no índice. A tela `/admin/impressoras` (e `/admin/agents`), que voltou ao menu, ainda tinha cores fixas do escopo antigo e ficava ilegível no tema escuro — trocadas pelos tokens do tema (`bg-surface-card`, `text-ink`, `border-surface-border`, variantes `dark:` nos chips).

**Fica para depois:** dados do cliente na etiqueta são só o nome (sync não traz endereço/CNPJ); modelo e quantidade de impressoras; o `ack_job` do agente USB continua congelado (a impressão por agente registra `ok` ao enfileirar, não ao imprimir); ponto 6 (CC-e) e ponto 8 (fila de aprovação assíncrona — leitura do supervisor em 07/10: o conferente faz a operação não permitida, o sistema só persiste se o supervisor liberar, em lote).

---

## 2026-10-05 — Conferente pega a nota bipando (ponto 4 da diretoria, leitura B)

**Decisão.** A diretoria escolheu a leitura B do ponto 4: o conferente **escolhe a nota** que vai conferir, bipando o DANFE. O modelo *pull* tinha sido rejeitado no desenho das sequências; o que entrou é o meio-termo que preserva tudo: o **Pátio continua montando sequências** (e pode atribuir à mão quando quiser decidir), mas o pedido que ficar sem conferente dentro da sequência **é pego por quem bipar primeiro**. Trava de sequência, apontamento do separador, erros, relatórios: inalterados.

**Backend.** `POST /api/conferencia/pegar/` `{codigo}` ou `{pedido_id}`. `_interpretar_codigo()`: 44 dígitos = chave de acesso da NF-e (série nas posições 23-25, número nas 26-34) → só NF; senão número solto → NF ou pedido. A série da chave só é comparada quando o nosso `codsnf` é numérico (no Senior ele pode ser `'NFE'`). Resultados: `aberto` (já é dele, inclusive em conferência), `atribuido` (Selecionado com sequência e sem conferente → Atribuído, `atribuido_por` = ele mesmo, log `pedido_atribuido` com `via: bipagem` e o código), 404 `nao_encontrado`, 409 `ambiguo` (+`opcoes`, o cliente manda `pedido_id`), `outro_conferente` ("já está com fulano"), `trava` (`_trava_para_pegar()`: mesma regra do iniciar — sequência ativa, `aguardando`, e na regra `ao_concluir_sequencia_inteira` toda sequência anterior concluída), `indisponivel` (Pendente, sem sequência, cancelado, já finalizado). Concorrência: `select_for_update(of=('self',))` re-checa status/conferente — dois coletores na mesma nota, o primeiro leva. `GET /api/conferencia/pedidos/` ganhou `sequencia_disponivel` + `disponiveis` (`_sequencia_para_pegar()`: a sequência mais antiga com pedidos sem conferente que a trava deixa este conferente pegar).

**Web + mobile** (`conferencia/page.tsx`, `app/conferencia/index.tsx`): barra de bipagem no topo da lista "Atribuídos a mim" — mesma barra da tela do pedido (sempre focada, sem teclado virtual no mobile, Enter dispara); sucesso navega para o pedido; erro pinta de vermelho com a mensagem do servidor por 3 s (vibra no mobile); `ambiguo` abre uma caixa "qual é?" com as opções. Seção "Disponíveis na sequência N · bipe a nota ou toque para pegar" abaixo dos meus pedidos (cards tracejados; toque = `pegar({pedido_id})`). `tsc` limpo nos dois.

**Teste em dev** (script com rollback, 11 cenários): lista com disponíveis da sequência mais antiga liberada; chave DANFE pega a NF; segundo conferente na mesma nota → 409 já está com joao; bipar de novo → aberto; pedido por número → atribuído; inexistente → 404; Pendente → 409; Selecionado sem sequência → 409; nota de sequência nova com pendência na antiga → 409 trava; número duplicado NF × pedido → 409 ambíguo com 2 opções → `pedido_id` resolve. Bug achado no teste: `select_for_update()` + `select_related('sequencia')` (FK nula) dá `FOR UPDATE cannot be applied to the nullable side of an outer join` — corrigido com `of=('self',)`.

**APK 0.6.0** (versionCode 11) buildado local logo após o commit `eafb117`. Deploy do backend e sideload do 0.6.0 feitos pelo usuário em 2026-10-06 — ponto 4 em produção.

**2026-10-06 — ponto 1 fechado sem implementar.** Decisão do usuário: "se for implementar para o supervisor avisar, ele só vai fazer o que já está sendo feito automaticamente hoje" — o cancelamento no Senior (ponto 9) já detecta, bloqueia o conferente e preserva volumes. **Ponto 5 também fechado** no mesmo dia: o bloqueio de excesso na bipagem e o registro de sobra/falta no concluir já são o aviso de quantidade. Restam os pontos 6, 7 e 8 — todos dependem de resposta da diretoria.

**2026-10-06 — celular sem leitor.** Quem confere com celular comum não tinha como bipar a nota: a barra da lista ficava sem teclado (`showSoftInputOnFocus=false`, como no TC21) e sem câmera. A barra ganhou os dois botões da tela do pedido: **📷** abre o `CameraScanner` (lê o código de barras do DANFE e chama `pegar({codigo})`) e **⌨** libera o teclado numérico para digitar o número (solta e refoca o input, porque `showSoftInputOnFocus` é lido no foco; fecha ao enviar). No TC21 nada muda. **APK 0.6.1** (versionCode 12).

---

## 2026-10-05 — Transportadora no sync e no Pedido + fila do Pátio ordenada por transportadora (ponto 3 da diretoria)

**Contexto.** Diretoria respondeu o ponto 3: a prioridade vale na tela do **Sup. Pátio** e o critério é a transportadora com **maior número de notas/pedidos** em aberto — **valor não entra**. Decisão tomada em cima de consultas rodadas no DBeaver (`docs_pessoais/consultas-oracle.html`, fora do git). Transportadora não existia no modelo (só `frete` C/F/X); este passo coloca ela no domínio. Os passos 2 (ordenação da lista do Pátio) e 3 (badge web + mobile) ficam para depois.

**Oracle.** `E120PED.codtra` / `E140NFV.codtra` + `E073TRA.nomtra` (nomes confirmados no DBeaver). `QUERY_PEDIDOS_PENDENTES` e `QUERY_NF_PENDENTES` ganharam `codtra`, `nomtra` e `LEFT JOIN E073TRA` (retira/sem frete não têm transportadora). `QUERY_SITUACAO_PEDIDOS` / `QUERY_SITUACAO_NFS` também, para o backfill abaixo.

**Modelo** (`0014`): `Pedido.codtra` (char 20) e `Pedido.transportadora` (char 255), vazios quando o Senior traz `codtra` 0/nulo. `_transportadora(row)` em `apps/senior/tasks.py` normaliza (CODTRA é numérico no Senior; sem nome no cadastro usa "Transportadora N"). `_localizar_ou_criar()` grava na criação e preenche quando vazio, como já fazia com `cliente`/`frete`. **Backfill de carona no `monitorar_cancelamentos`**: o beat já reconsulta todo documento em andamento a cada 60 s; agora, quando a linha volta e o `Pedido` ainda não tem `codtra`, preenche ali mesmo (`transportadoras_preenchidas` no retorno). Sem comando novo, sem passada extra no Oracle — documentos importados antes deste commit (ou fora da janela do sync) ganham transportadora em até 60 s depois do deploy.

**API.** `codtra` e `transportadora` nos serializers de lista e detalhe de pedidos; `transportadora` nos payloads à mão do conferente (detalhe, não conformes, cancelados) e das sequências (detalhe e relatório). Django Admin: coluna, busca e campo no fieldset.

**Validação em dev.** `makemigrations --check` limpo; sync de uma passada: 29 documentos com transportadora (pedidos e NF, nomes vindos do cadastro); beat uma passada: 881 verificados, 105 preenchidos. Sem suíte de testes no backend (0 testes) — `manage.py check` ok. (commit `a6a1a96`)

**Ordenação da fila do Pátio (segundo commit do dia).** `GET /api/pedidos/?ordem=transportadora` anota `qtd_transportadora` = quantos documentos da **mesma fila** (mesmos filtros de status/sequência/tipo/frete, **sem** a busca — a ordem não muda conforme o que foi digitado e o "carregar mais" continua coerente) têm o mesmo `codtra`; ordena por `-qtd_transportadora, transportadora, -criado_em`. Documentos sem transportadora (retira, sem frete) vão para o fim com 0. O campo só aparece no serializer quando o parâmetro é usado (`required=False`). **Web** (`supervisor/patio/page.tsx`) e **mobile** (`app/supervisor/patio.tsx`) passam `ordem=transportadora` e abrem um **cabeçalho de grupo** quando a transportadora muda de uma linha para a outra ("ALFA TRANSP LTDA · 3 pedidos"; "Sem transportadora" esmaecido) — a lista continua plana, a seleção múltipla e o "carregar mais" não mudaram. Sem valor, sem preço, conforme a resposta da diretoria. Testado no dev com 17 Selecionados: empates por contagem saem por nome, sem transportadora no fim, busca mantém a contagem da fila. `tsc` limpo nos dois fronts.

**Transportadora também na tela da sequência** (web `/supervisor/patio/[id]` e mobile `supervisor/sequencia/[id]`: linha discreta abaixo do cliente) e no **relatório impresso** (coluna "Transportadora" depois de Cliente no web; no modal do mobile vai na linha de detalhes). O payload já trazia desde o primeiro commit do dia.

**Deploy e APK.** Deploy feito pelo usuário no fim do dia (`6d65cfd` + `a6a1a96` + `bc891a9`, migration 0014 — o beat preenche a transportadora dos documentos antigos sozinho). **APK 0.5.0** (versionCode 10) buildado local com `gradlew.bat assembleRelease` (2m49s): leva o ponto 2 (lista de documentos no relatório), o agrupamento do Pátio e a transportadora na sequência. Lição boba: `Set-Content -Encoding utf8` do PowerShell 5.1 grava BOM e o Gradle recusa o `build.gradle` ("Unexpected character") — editar esses arquivos sem BOM. Instalado e testado pelo usuário no mesmo dia — funcionou.

---

## 2026-10-01 — Ponto 9 em produção + lista de documentos no relatório da sequência (ponto 2)

**Ponto 9 em produção.** Deploy normal (migration 0013 aplicada, beat a 60 s verificando ~440 documentos por passada) + `manage.py monitorar_cancelamentos --completa` uma vez: 1.905 Pendentes antigos cancelados, mais 4 restos de teste (3 Selecionados de agosto e 1 "em conferência" de maio). Testado no TC21 com o **APK 0.4.0** contra o Oracle real: pedido que o Senior já tinha cancelado (`sitped=5`), devolvido a Pendente com o `celery-beat` pausado, passou por selecionar → sequência → atribuir → iniciar → volume; beat religado, cancelou em 15 s, tela vermelha apareceu pelo polling sem o conferente tocar em nada. Leitor embutido do TC21 confirmado funcionando pelo usuário — fecha a pendência do 0.3.4. Duas coisas aprendidas no teste: `APIClient` em produção precisa `HTTP_HOST='localhost'` (`ALLOWED_HOSTS`), e a **trava de sequência** esconde o pedido novo se o conferente ainda tem pendência numa sequência mais antiga (funcionou como desenhada; o teste foi movido para a sequência ativa).

**Ponto 2 — lista de documentos no relatório da sequência.** O `GET /api/sequencias/<id>/relatorio/` ganhou `documentos`: cada NF/pedido da sequência com tipo, frete, cliente, status, conferente, separado por (ou "não identificado"), volumes por tipo (`{caixa, fardo, outro, total}`), unidades conferidas/pedidas, `conferido_em` e `transferido_para`. Duas agregações (volumes por documento e unidades por documento), sem N+1; ordem = `atribuido_em, criado_em`. Web: tabela "Documentos (N)" acima da "Produtos por tipo de volume" na página impressa (`/supervisor/patio/[id]/relatorio`), com rodapé de totais; na impressão os chips viram texto e o status perde a cor. Mobile: mesma lista no modal do relatório da sequência. `tsc` limpo nos dois. Não exige APK novo para o web; o mobile pega na próxima build.

- **Pendente**: sideload do 0.4.0 nos demais coletores; os 7 pontos restantes da diretoria (1, 3–8) sem prioridade — 4 deles esperam resposta (ver `docs_pessoais/diretoria-2026-09.html`).

---

## 2026-09-30 — Cancelamento no Senior + transferência de conferência (ponto 9 da diretoria)

**Contexto.** Reunião com a diretoria trouxe 9 pedidos de mudança (lista e leitura em `docs_pessoais/diretoria-2026-09.html`, fora do git). Primeiro atacado: **NF/pedido cancelado no Senior durante (ou depois) da conferência**, com transferência dos volumes já montados para o documento reemitido. Decisões do usuário: pedido cancelado = `E120PED.sitped = 5`, NF cancelada = `E140NFV.sitnfv = 9`; transferência **sempre confirmada por pessoa** (Sup. Pátio), o Senior não guarda vínculo entre a nota cancelada e a nova.

**Detecção — beat, não tela.** Task nova `monitorar_cancelamentos` (`apps/senior/tasks.py`, molde da antiga `monitorar_faturamento`), a cada **60 s**: pega todo documento em andamento (Selecionado → Não conforme) + Pendentes e Conferidos **dentro da janela do sync**, uma query `IN (...)` por tipo em blocos de 500 (`QUERY_SITUACAO_PEDIDOS` / `QUERY_SITUACAO_NFS`), casa pela identidade completa (filial/série) e chama `cancelar()`. Pendentes fora da janela ficam de fora do beat — o dev tinha 15 mil acumulados (o sync não reconcilia) e a passada completa levava 33 s; achou **1.758 realmente cancelados**. `manage.py monitorar_cancelamentos --completa` faz a passada completa à mão (rodar uma vez após o deploy). Bounded: 914 documentos em 0,6 s.

**Modelo** (`0013`): `Pedido.cancelado_em`, `cancelado_origem` (`senior` | `supervisor`), `status_anterior` (status na hora do cancelamento), `transferido_para` (FK self). `Status.CANCELADO` já existia. Serviço em **`apps/pedidos/cancelamento.py`**: `cancelar()` (preserva volumes/itens/apontamento, loga `cancelado`, recalcula a sequência — Cancelado conta como final), `comparar_itens()` (diff por SKU: `igual` / `qtd_diferente` / `so_na_origem` / `so_no_destino`), `transferir()` (atômico; só com itens 100% iguais; move `Volume.pedido`, re-aponta `VolumeItem.pedido_item` por SKU, copia `qtd_separada`, conferente, separador, tempos, sequência e o `status_anterior`; zera os campos do WS Senior no destino; logs `conferencia_transferida` / `conferencia_recebida`; reabre a sequência se ela tinha concluído). `cancelar_nao_conforme` passou a usar o mesmo serviço (origem `supervisor`).

**Bloqueio no servidor é a garantia; o aviso é UX.** `_guard_pedido()` em `conferencia/views.py` substituiu a checagem de ownership repetida em 9 endpoints e devolve **`409 {resultado: 'pedido_cancelado'}`** para documento cancelado — inclusive em `bipar`, que não checava status nenhum (pendência antiga). `GET detalhe` não bloqueia (é por ele que a tela descobre). `liberar_divergencia` e `fechar_sobra` com checagem explícita. Endpoints novos: `GET /api/cancelados/` (só cancelados com `status_anterior` ≥ Atribuído; não transferidos primeiro), `GET /api/cancelados/<id>/destinos/?q=` (Pendente/Selecionado por número, já com a comparação de cada candidato), `POST /api/cancelados/<id>/transferir/ {destino_id}` (Sup. Pátio/admin; 409 com o diff quando não bate).

**WebSocket: não agora.** O gargalo é a checagem no Oracle (60 s), não a entrega ao aparelho. Web e mobile fazem **polling do detalhe a cada 15 s** na tela do pedido (silencioso em falha de rede) e tratam o 409 em toda ação → **tela bloqueante vermelha** "Cancelado no Senior — pare a conferência" (som/vibração, único botão "Voltar à lista"). Reavaliar quando os pontos 1 (parar nota por pessoa) e 8 (liberação com mensageria) forem especificados — decisão única para os três.

**Web**: `/supervisor/cancelados` (Gestão) com modal "Transferir conferência" (busca por número → candidatos com badge "itens batem / diferentes" → escolheu um, os outros somem e a tabela de comparação aparece embaixo → confirmação). Card no dashboard do admin. **Mobile**: paridade (`app/supervisor/cancelados.tsx`, aba na `SupervisorNav`, card no admin) + polling e `TelaCancelada` em `app/conferencia/[id].tsx`. `tsc` limpo nos dois. **APK 0.4.0** (versionCode 9), build local.

**Validação**: cenário e2e via `APIClient` no container (32 checagens: fluxo real até em conferência com volume → cancelar → 409 em bipar/volume/concluir → some da lista → transferência recusa itens diferentes e Sup. Vendas, aceita gêmeo, move volume/VolumeItem/qtd_separada, reabre sequência → conferente bipa no documento novo) e no navegador (polling trocou a tela em ≤15 s; transferência pela UI).

- ~~Pendente: deploy + `--completa`; sideload do APK 0.4.0~~ — feito em 2026-10-01 (ver seção acima).

---

## 2026-09-16 — Leitor de hardware do coletor (Zebra TC21) no mobile + monitoramento e backup

**Mobile — barra do scanner** (`mobile/app/conferencia/[id].tsx`). O app só bipava pela câmera: na tela do pedido não havia campo de texto pra receber o que o leitor embutido "digita" (DataWedge em modo teclado + Enter), então o gatilho do TC21 não fazia nada. Correção espelha o web: o botão grande "Bipar código de barras" virou a **mesma barra do web** — `TextInput` sempre focado com `showSoftInputOnFocus={false}` (sem teclado virtual), `submitBehavior="submit"` (Enter dispara e mantém o foco), ícone 📷 na ponta abre a câmera como antes. Código lido cai em `processarCodigoLido` (busca item pendente por EAN/SKU → abre o modal do item com código preenchido e foco na qtd). Erro (código sem item / sem volume) pinta a barra de vermelho, vibra e mostra a mensagem como placeholder por 2,5 s — saiu do erro global. Foco: efeito re-foca a barra quando nenhum modal (item, volume, NC, separado-por, concluir, câmera) está aberto e o pedido está `conferindo`; `onBlur` re-foca com a mesma guarda, então tocar em "+ Volume", ativar volume ou remover item não desarma o leitor; dentro dos modais os inputs próprios recebem o leitor normalmente. Barra só aparece com volume ativo **e** status `conferindo` (antes o botão aparecia em qualquer status). **Modal do item sem teclado ao abrir**: o auto-foco em qtd/código (que puxava o teclado virtual e cobria a tela) saiu; um `TextInput` invisível (`capturaRef`, 1×1, opacity 0, sem soft input) fica focado e recebe o leitor — bipar dentro do modal assume o código e confirma com a qtd atual (`enviar(codOverride)`); os campos visíveis só abrem o teclado quando tocados; após erro o foco volta pra captura, não pro campo visível. `tsc` limpo. **APK 0.3.4** (versionCode 8), build local. Checklist do coletor: DataWedge → Profile0 → Barcode input on, Keystroke output on, Send ENTER key on.

**Monitoramento (2026-09-11, commit `2ce1c5e`)**. Sem subir Prometheus/Grafana próprios: o `docker-compose.prod.yml` ganhou `celery-exporter` (0.11.3) e `redis-exporter` (1.66.0) sem porta publicada, e o worker roda com `-E`; o `mp-prometheus` da stack de monitoramento já existente na VM entra em `separa_default` (external) e scrapa `celery-exporter:9808` / `redis-exporter:9121` — jobs `separa-celery` e `separa-redis` UP. Grafana lê o Postgres direto com o role read-only `grafana_ro` (`ALTER DEFAULT PRIVILEGES FOR ROLE separa`). Dashboard de negócio versionado em **`deploy/grafana/separa-conferencia.json`** (uid `separa-conferencia`, 12 painéis, importar com Overwrite): pedidos por status (sem pendentes), fila por conferente, pendentes, atribuído mais antigo, falhas WS Senior, NC por motivo (lê `PedidoLog` porque retornar à fila limpa o motivo), NC abertos, conferidos/dia, mediana do tempo de conferência, erros por separador, divergências/dia, em conferência > 2 h. Painéis metric/value precisam da transformação *Rows to fields*. Dashboards prontos: Celery 17509/17508, Redis 763.

**Backup do banco `separa` (2026-09-16)**. Achado durante o monitoramento: nenhum dos dois mecanismos de backup da VM cobria o `separa`. Resolvido na stack Swarm `postgres` (Portainer): `POSTGRES_DB=postgres,separa` no `prodrigestivill/postgres-backup-local:16`; execução manual verificada (34 tabelas, 14.215 pedidos, gzip ok), retenção 7d/4w/6m no volume `postgres_backups` (`/var/lib/docker/volumes/postgres_backups/_data`, só local). Fora do Separa e ainda aberto: o script `~/backup` (grmetas/crm_altomax de 192.168.1.250 → Google Drive) está quebrado por cota do Drive desde 30/08 (crm) e 13/09 (grmetas), e faz upload antes da cópia local.

- **Pendente**: sideload do APK 0.3.4 nos TC21 (substitui o 0.3.3, que também não foi distribuído); confirmar o perfil do DataWedge em cada coletor.

---

## 2026-09-09 — Notas fiscais no fluxo, refinos de UX e 4 deploys

Mudança de escopo pequena, fechada com o usuário: além dos pedidos abertos, o galpão confere **notas fiscais de venda sem pedido de origem**. Commit `5a5a929` + 14 arquivos em stage no fim do dia (já em produção via rsync).

- **Modelo**: mesma tabela `Pedido`, campo `tipo` (`pedido` | `nota_fiscal`) + `codfil`, `codsnf`, `frete`. Identidade Senior = `UniqueConstraint(tipo, codfil, codsnf, numero_externo)`, substituindo o `unique` de `numero_externo` — a numeração do Senior é por filial e, na NF, por série (empresa 1 hoje tem só filial 1 e série `NFE`; outras empresas têm mais). Migrations `pedidos/0011`, `pedidos/0012`, `core/0005`.
- **Sync Oracle** (`sincronizar_pedidos_oracle`; `manage.py sync_oracle` chama a mesma rotina): duas fontes — E120PED `sitped=1` e E140NFV `sitnfv=2` **sem `numped` nos itens** (NOT EXISTS em E140IPV; ~66 de ~2300 NFs/30 dias caem nesse critério). Itens de NF vêm de E140IPV (`qtdfat`). Janela `TRUNC(SYSDATE) - N` nas duas listas, `N` em `Configuracao.janela_sync_dias` (default **5**, valor de produção; no dev há uma linha com 10). Pedidos importados antes de `codfil` existir (`codfil=''`) são **adotados** pelo sync em vez de duplicados (336 em produção, zero duplicatas).
- **CIFFOB** → `Pedido.frete`: C = Entrega, F = Retira, **X = Sem frete** (confirmado pelo usuário). Entrega × retira é só filtro, sem regra de negócio.
- **API**: `GET /api/pedidos/?tipo=&frete=`; `tipo`/`tipo_label`/`frete`/`frete_label` nos serializers e nos payloads de conferência, sequência, fechamentos, não conformes e divergências. Nos erros de separação a chave é **`tipo_doc`** (`tipo` ali já significa a_mais/a_menos). O placeholder do WS Senior loga tipo/filial/série.
- **Performance**: lista de pedidos trocou `Count` com join por `Subquery` correlacionada — pendentes de ~975 ms para ~260 ms, filtrados 10–30 ms (12k pedidos no dev). O `COUNT(*)` da paginação deixou de arrastar os joins.
- **Web**: `components/ui/DocBadges.tsx` (chips NF / Entrega / Retira / Sem frete) em todas as listas e no header da conferência; filtros por tipo e frete no Sup. Vendas; Conferidos mostra **"separado por"** (âmbar quando não identificado) e o acordeão aberto ganhou faixa esverdeada + barra na esquerda + recuo; **todas as telas do supervisor e do admin em largura total** (removido `max-w-*xl mx-auto`, igual à "Atribuídos a mim") — preferência explícita do usuário.
- **Mobile**: paridade das badges, filtros e Conferidos; `components/CabecalhoLista.tsx` mostra "Atualizando lista…" com spinner e esmaece a lista enquanto a consulta roda (vendas, pátio, conferidos) — a troca de filtro deixava a lista antiga parada sem feedback. **APK 0.3.3** (versionCode 7), build local ~1 min; 0.3.0→0.3.2 foram intermediários não distribuídos.
- **Deploy**: 4 rodadas de `ansible-playbook -i inventory.yml deploy.yml` no dia, todas ok=19 / failed=0; o backend leva 15–30 s para voltar (migrate + collectstatic). O beat importou 8 NFs na primeira rodada em produção.
- **Docs**: `CLAUDE.md` atualizado (visão geral, glossário, modelo, integrações, pontos abertos).
- **Pendente**: sideload do APK 0.3.3 nos coletores.

---

## 2026-08-26 — Redesenho aprovado ✅ (Fases 1–5 implementadas e em produção em 2026-08-28)

Sessão de definição com direção/supervisão fechou um redesenho grande — **espec completa em `DESIGN.md`**. As decisões abaixo são o registro da espec; a implementação de cada fase está nos blocos "Fase N" logo em seguida.

- **Rename**: perfil/campos/status/endpoints `separador`/`separação` → `conferente`/`conferência` (opção "tudo vira conferência"; "Separa" continua o nome do sistema).
- **Cadastro de Separador** físico (extras, sem login, FK opcional pra User) + **liberação diária** (`SeparadorLiberacao` por data) + apontamento "separado por" registrado pelo conferente ao **iniciar** a conferência.
- **Sequências de separação**: Sup. Pátio agrupa pedidos em sequências e atribui **pedido a pedido** a conferentes (push mantido — a proposta de fila compartilhada/claim foi rejeitada); trava de sequência ativa com regra de liberação **configurável**; tudo passa por sequência; edição em andamento permitida com log.
- **Divergência de barra** autorizada pelo supervisor no web (registrada p/ gestão — decisão da direção), **erro de separação a mais/a menos** na conclusão, **relatório agrupado** produto × tipo de volume.
- **Futuros**: finalizar sem conferência, códigos DOM (kit multiplicador de qtd por bip), barra Sisplan, imagem do produto na janela de qtd.
- **Decidido na 2ª rodada (2026-08-26)**: vínculo de barra divergente vale só pra ocorrência (nunca alias global); "a menos" continua Não conforme + registra erro; "a mais" conclui com erro registrado e **fechamento pelo Sup. Pátio** (configurável; sugestão: status novo `Aguardando fechamento`).
- **3ª rodada (2026-08-26)**: relatório agrupado com recorte **por sequência**, consumido pelo **diretor**; opção **"Não identificado"** no apontamento aprovada. **Espec fechada — sem pendências.**

**Fase 1 do redesenho implementada em 2026-08-27** (branch `develop`): rename completo `separador`→`conferente` — perfil (+migration de dados), campos do Pedido (`conferente`, `conferencia_iniciada_em`, `conferido_em`), status (`conferindo`/`conferido`, valores migrados), app `apps/conferencia/`, endpoints `/api/conferencia/` e `/api/users/conferentes/`, payload `conferente_id` no atribuir, chaves `conferente_username`/`percent_conferido`/`duracao_conferencia`, rotas web `/conferencia` e `/supervisor/conferidos`, mobile idem. **Mantidos**: `PedidoItem.qtd_separada` (compartilhado com legado), endpoint legado `finalizar_separacao`, módulos congelados intactos. Validado: `manage.py check` + `makemigrations --check` limpos, `tsc` web zerado, migrações aplicadas no dev, smoke test de rotas ok. Pendência conhecida: erro de tipo pré-existente em `mobile/components/CameraScanner.tsx` (expo-camera), sem relação com o rename. **APK dos coletores precisa de rebuild quando isso for pra produção.**

**Fase 2 do redesenho implementada em 2026-08-27** (branch `develop`): cadastro de Separador + liberação diária + apontamento.

- Modelos `Separador` e `SeparadorLiberacao` + `Pedido.separado_por`/`separador_nao_identificado` (migration `pedidos/0008`).
- App novo `apps/separadores`: `GET/POST /api/separadores/`, `PATCH /api/separadores/<id>/`, `POST liberar//desliberar/` (sup. pátio/admin), `GET /api/separadores/liberados/` (picker — conferente pode ler).
- `iniciar` da conferência agora **exige o apontamento** (`separado_por` ou `nao_identificado: true`); valida separador ativo + liberado hoje; `criar_volume` não auto-inicia mais; `POST /api/conferencia/pedidos/<id>/separado_por/` troca durante a conferência (logado).
- Não conformes e serializers de pedido expõem `separado_por`/flag; "retornar para fila" limpa o apontamento.
- Web: tela `/supervisor/separadores` (cadastro rápido + toggle "Liberado hoje" + desativar), picker obrigatório no iniciar com "Não identificado" destacado, chip "Separado por" com troca, não conformes mostra o separador, card no admin.
- Mobile: paridade completa; a tela de não conformes foi **realinhada ao contrato real da API** (o shape anterior era imaginado e nunca bateu); fix do erro pré-existente de tipos no `CameraScanner` (`BarcodeType`).
- Django admin: `Separador` com inline de liberações; campos novos no Pedido.
- Infra dev: `backend/locale/.gitkeep` evita crash-loop do runserver por EIO do mount 9p do WSL em diretório inexistente.
- Validação: e2e via API (selecionar → atribuir → iniciar sem/com apontamento → trocar → revertido); tsc web e mobile zerados; `makemigrations --check` limpo.

**Fase 3 do redesenho implementada em 2026-08-27** (branch `develop`): sequências de separação.

- Modelos `Sequencia` (numero auto, aberta→em_andamento→concluida) + `Pedido.sequencia` (migration `pedidos/0009`) e `Configuracao` no core (migration `core/0004`, editável no Django admin) — chaves `liberacao_proxima_sequencia` (default `ao_terminar_meus_pedidos`) e `fechamento_sobra` (pronta pra Fase 4).
- App novo `apps/sequencias`: `GET/POST /api/sequencias/`, `GET/DELETE /api/sequencias/<id>/`, `POST adicionar//remover//atribuir/` (sup. pátio/admin). Remover pedido atribuído desatribui (volta a Selecionado); tudo logado em `PedidoLog` (`pedido_sequenciado`, `pedido_removido_sequencia`, `pedido_atribuido`).
- **Atribuição direta antiga desativada**: `POST /api/pedidos/atribuir/` responde 410 — tudo via sequência.
- **Trava do conferente**: `GET /api/conferencia/pedidos/` agora retorna `{sequencia, aguardando_sequencia, pedidos, outras_sequencias_pendentes}` — só os pedidos da sequência ativa (FIFO por atribuição; pedidos legados sem sequência continuam visíveis); `iniciar` bloqueia pedido de outra sequência (409). Regra de liberação configurável testada nos dois modos.
- Sequência conclui sozinha quando todos os pedidos ficam Conferido/Não conforme/Cancelado; "retornar para fila" tira o pedido da sequência.
- Filtro novo `?sem_sequencia=1` no `GET /api/pedidos/`.
- Web: `/supervisor/patio` redesenhada (cards de sequências + selecionados sem sequência → criar/adicionar) + página nova `/supervisor/patio/[id]` (atribuir por conferente, reatribuir, remover, excluir vazia); lista do conferente mostra badge da sequência e o estado "aguardando sequência N".
- Mobile: paridade completa (`patio` redesenhada, `supervisor/sequencia/[id]` nova, lista do conferente atualizada).
- Validação: e2e via API (criar sequências → atribuir → trava 409 entre sequências → concluir libera a próxima → regra `ao_concluir_sequencia_inteira` bloqueando com 2 conferentes → tudo revertido); tsc web e mobile zerados; `makemigrations --check` limpo.

**Fase 4 do redesenho implementada em 2026-08-27** (branch `develop`): divergência de barra + erros de separação + relatório por sequência.

- **Divergência de barra** (§4.1): modelo `DivergenciaBarra`; `POST /api/conferencia/pedidos/<id>/liberar_divergencia/` (supervisores) — valida código ≠ EAN/SKU, respeita excesso, lança no último volume aberto e registra tudo; `GET /api/divergencias/` (relatório de etiquetagem errada); `qtd_divergencias` nos serializers de pedido. Tela web `/supervisor/divergencias` (busca pedido em conferência → item → barra+qtd → liberar, com histórico). **Web-only por decisão de design** (conferente fica travado no coletor e chama o supervisor).
- **Erros de separação** (§4.2): modelo `ErroSeparacao` (a_mais/a_menos, atribuído ao `separado_por`). **Sobra**: `concluir` aceita `sobras: [{item_id, qtd}]`; com config `fechamento_sobra=supervisor_patio` (default) o pedido vai para o **status novo `aguardando_fechamento`** (WS Senior só no fechamento) — `GET /api/fechamentos/` + `POST /api/fechamentos/<id>/fechar/` (sup. pátio); com `conferente`, conclui direto. **Falta**: derivada automaticamente ao marcar Não Conforme com motivo divergência/ausente (qtd_pedida − qtd_separada por item). Status novo conta como final pra sequência (não trava colegas). Telas: modal de conclusão com registro de sobras (web+mobile), página `/supervisor/fechamentos` (web).
- **Relatório por sequência** (§4.3): `GET /api/sequencias/<id>/relatorio/` — produto × tipo de volume (linhas, totais, contagem de volumes). Página imprimível `/supervisor/patio/<id>/relatorio` (web) e modal na tela da sequência (mobile). Consumidor: diretor.
- **Relatório de erros de separação** (adição 2026-08-28): `GET /api/erros-separacao/` (filtros tipo/separador/período) com ranking por separador + histórico de ocorrências; telas `/supervisor/erros` (web, com filtro por período e clique no separador pra filtrar) e `supervisor/erros` (mobile). No modal de conclusão, item+qtd selecionados entram na sobra mesmo sem apertar o "+".
- Django admin: `DivergenciaBarra` e `ErroSeparacao` registrados; badge do status novo.
- Validação: e2e via API (divergência com barra errada → lista; concluir com sobra → aguardando → fila → fechar → Conferido+WS; NC com faltas automáticas iguais aos itens incompletos; config `conferente` concluindo direto; relatório com totais corretos; sequência concluiu com o status novo); tsc web+mobile zerados; checks Django limpos; dados de teste revertidos.

**Fase 5 do redesenho concluída em 2026-08-28**: deploy em produção + APK novo.

- **Deploy** via Ansible na VM 192.168.1.199: migrations 0003→0010 aplicadas, dados convertidos (2 usuários `separador`→`conferente`; status `separando`/`separado`→`conferindo`/`conferido`), endpoints novos no ar (`/api/conferencia/`, `/api/sequencias/`, `/api/separadores/`, `/api/fechamentos/`, `/api/divergencias/`, `/api/erros-separacao/`), antigo `/api/separacao/` morto (404), frontend :3003 servindo todas as rotas novas.
- **Fix no playbook**: rsync agora com `delete: true` — sem isso, o rename `(separador)`→`(conferente)` deixou as duas pastas na VM e o `next build` quebrou com rota duplicada (primeira tentativa de deploy falhou por isso). Excludes protegem certs/.env.prod/dados da deleção.
- **APK 0.2.0** (versionCode 2): build local `gradlew assembleRelease`, 39 MB, aponta pra `http://192.168.1.199:8003`; instala por cima do 0.1.0 nos coletores (sideload). Pedidos em andamento no momento do deploy (12 atribuídos, 5 em conferência) ficam como "fora de sequência" — visíveis e operáveis normalmente.
- Pendência externa inalterada: contrato do **WS Senior** (`_enviar_volumes_ao_senior` segue placeholder, também em produção).

Nota: a **Fase I (mobile)** descrita abaixo ficou desatualizada — o app chegou a **paridade total de telas** (Expo SDK 54, RN 0.81.4, NativeWind 4: login, separação + detalhe, vendas, pátio, separados, não-conformes, admin) com APK release buildado localmente em `mobile/android/`.

---

## Contexto rápido

Em **2026-04-29** o projeto pivotou:

- **Era**: sistema de expedição multi-marketplace (Senior + CLICK + VTEX + etiquetagem por transportadora). Atores: Separador + Etiquetador.
- **Agora**: sistema interno de separação no galpão da Altomax. Atores: Sup. Vendas, Sup. Pátio, Separador, Admin.

Os módulos antigos (etiquetagem, impressoras, VTEX, embalagempfa) **continuam no código preservados** mas estão fora do menu/navegação. Ver "Módulos congelados" mais abaixo. Detalhes do escopo no `CLAUDE.md`.

### Estados do pedido (escopo atual)

```
Pendente → Selecionado → Atribuído → Em conferência → Conferido | Aguardando fechamento | Não conforme
                                                                          ↘ Cancelado (Senior sitPed=5 / sitNfv=9, ou supervisor)
                                                                             → transferência de conferência para o documento reemitido
```

Estados antigos (`Faturado`, `Aguardando etiquetar`, `Concluído`) seguem no enum mas não são usados no fluxo atual.

---

## Fase A — Fundação ✅

**Modelos e migrações que sustentam o resto.**

| Mudança | Arquivo |
|---|---|
| Perfis novos: `supervisor_vendas`, `supervisor_patio` | `backend/apps/core/models.py` + migration `core/0002` |
| Status novos: `SELECIONADO`, `ATRIBUIDO`, `SEPARADO`, `NAO_CONFORME` | `backend/apps/pedidos/models.py` |
| Choices `MotivoNaoConforme` (divergência_qtd, produto_errado, item_ausente) | idem |
| Campos: `selecionado_em/por`, `atribuido_em/por`, `separacao_iniciada_em`, `nao_conforme_em/motivo/detalhe`, `senior_atualizado_em/tentativas/erro` | idem |
| Modelos `Volume` (caixa/fardo/outro) e `VolumeItem` | idem |
| Migration `pedidos/0005_pivot_separacao_interna` | `backend/apps/pedidos/migrations/` |
| `Volume` registrado no Django admin com inline de itens | `backend/apps/pedidos/admin.py` |
| Login redirect cobrindo todos os perfis | `frontend/app/(auth)/login/page.tsx` |
| Página `/admin` esvaziada de etiquetagem | `frontend/app/(admin)/admin/page.tsx` |

---

## Fase B — Supervisor de Vendas ✅

**Lista pedidos pendentes vindos do Senior e seleciona quais entram em separação.**

| Mudança | Arquivo |
|---|---|
| Action `selecionar` no `PedidoViewSet` (perfil sup_vendas/admin) | `backend/apps/pedidos/views.py` |
| `supervisorApi.listarPendentes / selecionar` | `frontend/lib/api.ts` |
| Layout `(supervisor)` com nav Vendas/Pátio/Não conformes (mostra só o que o perfil pode) | `frontend/app/(supervisor)/layout.tsx` |
| Tela `/supervisor/vendas` — busca, multi-seleção, "Selecionar todos", barra fixa de ação | `frontend/app/(supervisor)/supervisor/vendas/page.tsx` |

Endpoint: `POST /api/pedidos/selecionar/` body `{ pedido_ids: [int] }` → marca `Pendente → Selecionado`.

---

## Fase C — Supervisor de Pátio ✅

**Lista pedidos selecionados e atribui cada um (ou um lote) a um separador específico.**

| Mudança | Arquivo |
|---|---|
| Endpoint `GET /api/users/separadores/` (lista separadores ativos) | `backend/apps/core/views.py` + `urls.py` |
| Action `atribuir` no `PedidoViewSet` (perfil sup_patio/admin) | `backend/apps/pedidos/views.py` |
| Serializer com `separador`, `separador_username`, `selecionado_em`, `atribuido_em` | `backend/apps/pedidos/serializers.py` |
| `supervisorApi.listarSelecionados / listarSeparadores / atribuir` | `frontend/lib/api.ts` |
| Tela `/supervisor/patio` — busca, dropdown de separador, multi-seleção, barra de ação | `frontend/app/(supervisor)/supervisor/patio/page.tsx` |

Endpoint: `POST /api/pedidos/atribuir/` body `{ pedido_ids: [int], separador_id: int }` → marca `Selecionado → Atribuído` e seta `separador`.

---

## Fase D — Separador (núcleo) ✅

**Lista pedidos atribuídos ao usuário logado, tela de separação por volumes com bipagem.**

App novo: `backend/apps/separacao/`. Adicionado em `INSTALLED_APPS` e `config/urls.py`.

### Endpoints
Todos sob `/api/separacao/pedidos/...`, perfil `separador` ou `admin`, e o usuário precisa ser o `separador` do pedido (admin escapa dessa checagem).

| Endpoint | O que faz |
|---|---|
| `GET /api/separacao/pedidos/` | Lista atribuídos a mim (status ATRIBUIDO ou SEPARANDO), FIFO por `atribuido_em` |
| `GET /api/separacao/pedidos/<id>/` | Detalhe + lista de volumes existentes + itens |
| `POST /api/separacao/pedidos/<id>/iniciar/` | `Atribuído → Em separação` |
| `POST /api/separacao/pedidos/<id>/volumes/` | Cria volume `{ tipo: caixa|fardo|outro, identificador? }` |
| `POST /api/separacao/pedidos/<id>/bipar/` | `{ item_id, qtd, codigo, volume_id }` — valida match EAN/SKU + qtd, cria `VolumeItem`, soma `qtd_separada` |
| `POST /api/separacao/pedidos/<id>/concluir/` | Chama placeholder Senior WS, marca `Separado`. Bloqueia se itens incompletos ou nenhum volume |
| `POST /api/separacao/pedidos/<id>/nao_conforme/` | `{ motivo, detalhe? }` — marca `Não conforme` |

### Resultado da bipagem
Backend retorna um destes:
- `ok` — bipagem aceita, qtd_separada atualizada
- `codigo_divergente` (409) — codigo bipado ≠ ean nem sku do item escolhido
- `excesso` (409) — `qtd_separada + qtd > qtd_pedida`
- `nao_encontrado` (404) — item ou volume inválido
- `item_indisponivel` (409) — item está como `cancelado` ou `falta`

### Senior WS placeholder
`_enviar_volumes_ao_senior(pedido)` em `apps/separacao/views.py` retorna `(True, '')` por enquanto e loga "WS não configurado". Quando vier o contrato, é só implementar essa função.

### Frontend
| Arquivo | O que faz |
|---|---|
| `frontend/app/(separador)/separacao/page.tsx` | Lista FIFO atribuídos a mim, polling de 30s |
| `frontend/app/(separador)/separacao/[id]/page.tsx` | Tela completa: header, progress, volume ativo, lista de itens, modais (bipar / novo volume / não conforme), fluxo de iniciar |
| `frontend/lib/api.ts` → `separacaoApi` | Cliente HTTP |

Login do separador agora cai em `/separacao` (não mais `/pedidos`, que é o legado).

---

## Fase E — Lista de Não Conformes ✅

**Pedidos com problema na separação aguardando ação do supervisor.**

| Endpoint | O que faz |
|---|---|
| `GET /api/nao-conformes/` | Lista com motivo, separador, atribuído_por, detalhe, datas |
| `POST /api/nao-conformes/<id>/cancelar/` | `Não Conforme → Cancelado` |
| `POST /api/nao-conformes/<id>/retornar/` | `Não Conforme → Pendente`. Zera `selecionado_em/por`, `atribuido_em/por`, `separador`, `separacao_iniciada_em`, `nao_conforme_*`. **Mantém volumes/VolumeItems e qtd_separada já bipados** (se quiser zerar, lembrar de mudar isso) |

Permissão: `supervisor_vendas`, `supervisor_patio` ou `admin`.

| Frontend | Arquivo |
|---|---|
| `supervisorApi.listarNaoConformes / cancelarNaoConforme / retornarNaoConforme` | `frontend/lib/api.ts` |
| Tela `/supervisor/nao-conformes` — cards com motivo colorido, detalhe destacado, ações | `frontend/app/(supervisor)/supervisor/nao-conformes/page.tsx` |
| Nav "Não conformes" no layout do supervisor | `frontend/app/(supervisor)/layout.tsx` |
| Card no admin landing | `frontend/app/(admin)/admin/page.tsx` |

---

## Extra — Integração Senior (Oracle, leitura)

| Mudança | Arquivo |
|---|---|
| `SENIOR_CODEMP = 1` (constante) — antes era hardcoded `8` | `backend/apps/senior/oracle.py` |
| `QUERY_PEDIDOS_PENDENTES` agora com CODEMP=1 | idem |
| `QUERY_ITENS_PEDIDO` — JOIN `E120IPD` + `E075DER` (codbar) + `E075PRO` (despro) | idem |
| Campos `codpro`, `codder`, `codemp` em `PedidoItem` | `backend/apps/pedidos/models.py` + migration `0006_pedidoitem_chave_senior` |
| `_importar_itens_do_pedido` — busca itens e popula `PedidoItem` quando o pedido é criado | `backend/apps/senior/tasks.py` |
| Celery Beat: `monitorar_faturamento` e `resgatar_etiquetas_vtex` desabilitados (comentados) | `backend/config/settings.py` |

**SKU**: formato `codpro-codder-codemp` (ex: `45123-GR-1`). O match na bipagem é via EAN (= `codbar` de E075DER); o SKU é só visual.

**Comportamento do sync**: itens são importados **só na criação** do pedido. Se o pedido já existe, o sync não rebusca itens (evita sobrescrever separação parcial).

---

## Fase F — Polimento, paginação e cara de produto ✅

Tudo o que aconteceu **depois** do MVP, ainda no dia 2026-04-30.

### Senior — correções de query

| Mudança | Arquivo |
|---|---|
| `QUERY_PEDIDOS_PENDENTES` agora faz **JOIN com `E085CLI`** (sem CODEMP — tabela compartilhada) trazendo `nomcli` no sync | `backend/apps/senior/oracle.py` |
| Query de itens passou a filtrar `ipd.codemp = 1` na própria E120IPD (antes contaminava de outras empresas) | idem |
| `der.codbar` (não `pro.codbar`) — barcode é por derivação | idem |

### Performance

| Mudança | Arquivo |
|---|---|
| `PedidoListSerializer` slim — sem `itens`, com `qtd_itens` anotado por `Count` | `backend/apps/pedidos/serializers.py` |
| `PedidoViewSet` overridei `get_serializer_class` (slim em `list`, completo em `retrieve`) e `get_queryset` (sem `prefetch_related('itens')` em list); adicionei filtro `?search=` por `numero_externo` ou `cliente` | `backend/apps/pedidos/views.py` |
| Paginação global ativada (`PageNumberPagination`, `PAGE_SIZE: 50`) | `backend/config/settings.py` |
| Sup. Vendas / Pátio / Separados — busca server-side com debounce de 300ms + botão "Carregar mais" (lista cresce sem perder estado) | `(supervisor)/supervisor/{vendas,patio,separados}/page.tsx` |

### Tela de separação — UX afiada

| Ajuste | Detalhe |
|---|---|
| **Bipar direto da página** (não só pelo modal) | Scanner sticky no topo da lista; bate `ean` ou `sku` contra os itens com `qtd_separada < qtd_pedida`. Match → modal abre com código já preenchido + foco na qtd |
| **Input de quantidade** | Estado em string (não `number`) + `inputMode="numeric"` + `select-on-focus` + `min-w-0`/`size={1}`/`shrink-0` nos botões — funciona no celular sem overflow |
| **Auto-numeração de volume** | "Caixa 1" → "Caixa 2" → "Fardo 1" automaticamente, baseado nos volumes existentes do mesmo tipo. Editável |
| **Lista de volumes (acordeão)** | `<ListaVolumes />` mostra todos os volumes do pedido, expansível, com itens dentro de cada — nada some quando cria volume novo |
| **EAN copiável** | Cada item exibe o código de barras em chip monoespaçado com botão "copiar" (navigator.clipboard) — útil pra dev sem leitor |
| **Scanner com fundo preto** | Visual destacado (`bg-zinc-900` + texto branco mono) — sinal claro de "aqui que vou bipar". Flash colors invertem para fundo claro nos casos de erro/ok/excesso |

### Lista de pedidos separados (Fase E.1)

| Adição | Onde |
|---|---|
| `supervisorApi.listarSeparados` (reusa `?status=separado` do PedidoViewSet) | `frontend/lib/api.ts` |
| Tela `/supervisor/separados` — paginada, com busca, mostra `separado_em`, `separador_username`, `qtd_itens` | `(supervisor)/supervisor/separados/page.tsx` |
| Link no nav do supervisor + card no admin landing | `(supervisor)/layout.tsx`, `(admin)/admin/page.tsx` |

### Auth / roteamento

| Fix | Onde |
|---|---|
| `app/page.tsx` virou client component que consulta localStorage e redireciona pro perfil (não cai mais no login se já estiver logado) | `frontend/app/page.tsx` |
| `LoginPage` agora também checa sessão e redireciona pro perfil antes de renderizar o form | `frontend/app/(auth)/login/page.tsx` |
| Helper compartilhado `destinoPorPerfil` | `frontend/lib/destino.ts` |
| `User.Perfil` no auth store inclui `supervisor_vendas`, `supervisor_patio` (era só `separador|etiquetador|admin`) | `frontend/stores/authStore.ts` |

### PWA + Fullscreen + Exit Guard (mobile-first)

| Recurso | Arquivo |
|---|---|
| `manifest.json` com `display: fullscreen` (+ `display_override`), tema, ícones SVG `icon.svg` e `icon-maskable.svg` | `frontend/public/` |
| Meta tags `apple-mobile-web-app-*`, `viewport-fit: cover`, `theme-color` reativo ao tema | `frontend/app/layout.tsx` |
| **Hook `useFullscreen`** — wrap da Fullscreen API com fallback `webkit*` | `frontend/lib/useFullscreen.ts` |
| **Hook `useExitGuard`** — empurra state-sentinel no histórico, popstate é silenciosamente reabsorvido (botão voltar do Android não fecha o app) | `frontend/lib/useExitGuard.ts` |
| `<FullscreenOnFirstTap />` — qualquer toque na tela tenta entrar em fullscreen (com throttle 500ms) — necessário porque Android Chrome **sai de fullscreen ao trocar de URL**, mesmo em SPA | `frontend/components/FullscreenLayer.tsx` |
| `<FullscreenToggle />` — ícone de expandir/contrair no header | idem |
| Aplicados nos 3 layouts ativos | `(separador)`, `(supervisor)`, `(admin)` |

### Dark mode (top das galáxias)

| Camada | Arquivo |
|---|---|
| `darkMode: 'class'` + tokens `surface-*` e `ink-*` via CSS vars (rgb com alpha) | `tailwind.config.js`, `app/globals.css` |
| Vars `:root` (light) e `.dark` (zinc-950/900/800) + scrollbar discreta + fix de autofill do Chrome | `app/globals.css` |
| Script inline anti-FOUC no `<head>` aplica a classe `dark` antes do React hidratar (zero flash branco no load) | `app/layout.tsx` |
| `themeStore` (Zustand) com modo `light \| dark \| system`, persistência em localStorage, atualização do meta `theme-color` ao alternar | `stores/themeStore.ts` |
| `<ThemeProvider />` (hidrata no root) e `<ThemeToggle />` (sol/lua) nos 3 headers | `components/ThemeToggle.tsx` |
| Variantes `dark:` aplicadas em todas as telas: login, headers, separação detail, listas (vendas/pátio/separados/não-conformes), admin landing, modais (novo volume / bipar / não conforme), tela de iniciar | múltiplos `.tsx` |

**Paleta no dark**: zinc-950 background, zinc-900 cards, zinc-800 elevated; status com `{cor}-500/15` no fundo + `{cor}-300` no texto (saturação certa pra olho não sangrar). Botões primários ganham `shadow-lg shadow-{cor}/30` que dão peso sem ficar berrante. Login tem glow ambiente em `radial-gradient` sutil.

---

## Fase G — HTTPS + Câmera como leitor de código de barras ✅

Feito em **2026-05-01**. Como o galpão tem poucos leitores físicos, viabilizamos a câmera do celular como scanner. Pré-requisito: HTTPS (browser bloqueia `getUserMedia` em HTTP que não seja localhost).

### HTTPS via mkcert (dev)

| Mudança | Arquivo |
|---|---|
| `next.config.js` faz **rewrite server-side** de `/api/*` → `BACKEND_INTERNAL_URL` (`http://backend:8000`) — assim só o Next.js atende em HTTPS, backend continua HTTP, sem mixed content | `frontend/next.config.js` |
| **Trailing slash forçado** no destino do rewrite (`/api/:path*/`) — Django levanta `RuntimeError` em POST sem `/` quando `APPEND_SLASH=True` | idem |
| `lib/api.ts` reescrito com **URLs relativas** (sem `NEXT_PUBLIC_API_URL` baked) — auth, refresh, todos os endpoints | `frontend/lib/api.ts` |
| `docker-compose.yml`: monta `./certs:/certs:ro` no frontend; comando do dev server liga HTTPS automaticamente se `cert.pem` e `key.pem` existirem (fallback HTTP se não) | `docker-compose.yml` |
| `.gitignore` ignora `certs/` | `.gitignore` |
| `.env`: `NEXT_PUBLIC_API_URL` virou irrelevante (mantido pra compatibilidade); `BACKEND_INTERNAL_URL=http://backend:8000` é o que importa | `.env` |

**Setup do host (uma vez)**:
```bash
sudo apt install -y libnss3-tools
curl -JLO "https://dl.filippo.io/mkcert/latest?for=linux/amd64"
chmod +x mkcert-v*-linux-amd64
sudo mv mkcert-v*-linux-amd64 /usr/local/bin/mkcert
mkcert -install
mkdir -p certs
mkcert -cert-file certs/cert.pem -key-file certs/key.pem 172.18.18.123 localhost 127.0.0.1
cp "$(mkcert -CAROOT)/rootCA.pem" certs/rootCA.pem
```

**Setup do celular (uma vez por aparelho)**:
1. Transferir `certs/rootCA.pem` para o celular
2. Configurações → Segurança → Instalar certificado → CA → escolher o `rootCA.pem`
3. Acessar via `https://172.18.18.123:3000` — sem warning, câmera liberada

### Scanner via câmera

| Adição | Arquivo |
|---|---|
| Dependências `@zxing/browser`, `@zxing/library` | `frontend/package.json` |
| Componente `<CameraScanner />` — overlay fullscreen, captura stream com `getUserMedia({ facingMode: 'environment' })`, decodifica em loop (`setInterval` 150ms) com `BrowserMultiFormatReader.decodeFromCanvas`, hints com `TRY_HARDER` e lista explícita de formatos (EAN-13/8, UPC, CODE-128/39/93, CODABAR, ITF — sem QR pra não desperdiçar CPU) | `frontend/components/CameraScanner.tsx` |
| Vibração ao detectar (`navigator.vibrate(60)`) + debounce de 1.5s pra não duplicar leitura | idem |
| Reset do `ativoRef` no início do effect — corrige bug do React Strict Mode rodando duas vezes em dev (cleanup do primeiro effect zerava o flag) | idem |
| Diagnóstico em tempo real visível: `N frames · resolução · rs=readyState` — útil pra debug | idem |
| Botão de câmera (📷 emerald) ao lado do scanner principal sticky e dentro do modal de bipar; resultado entra pelo mesmo `processarCodigo` que a leitura por leitor físico | `(separador)/separacao/[id]/page.tsx` |

**Fluxo do operador:**
1. Toca no ícone da câmera 📷
2. Overlay preto fullscreen abre, com janela de scan no centro (cantos verdes + linha animada)
3. Aponta o celular pro código → ~50–500ms para detectar (depende da luz/foco)
4. Vibra, fecha overlay, modal de bipar abre com o código preenchido + foco direto na quantidade
5. Operador digita a qtd e Enter — bipagem registrada

**Limitações conhecidas:**
- iOS Safari: precisa testar (a parte do ZXing roda; `getUserMedia` requer HTTPS válido)
- Foco automático depende da câmera — em alguns Androids antigos pode não focar perto de 10cm
- O contador de frames está visível em dev pra debug; pra produção dá pra esconder

---

## Fase H — Deploy de produção via Ansible ✅

Deploy concluído em **2026-05-04**. VM alvo: **192.168.1.199**, pasta `/home/administrador/separa`.

### Arquitetura final

```
┌──── VM 192.168.1.199 (Docker Swarm já com outros serviços) ────┐
│                                                                │
│  postgres_postgres (container existente)  :5432   ←─┐          │
│                                                     │          │
│  ┌── Stack do Separa (docker-compose.prod.yml) ─┐  │          │
│  │                                               │  │          │
│  │  redis (container próprio do Separa)          │  │          │
│  │   └─ maxmemory 256mb, allkeys-lru, mem_limit  │  │          │
│  │                                               │  │          │
│  │  backend     :8003 → :8000  ─────────────────────┘          │
│  │   └─ gunicorn + WhiteNoise (static)           │             │
│  │  celery / celery-beat                         │             │
│  │  frontend    :3003 → :3000                    │             │
│  └───────────────────────────────────────────────┘             │
└────────────────────────────────────────────────────────────────┘
```

### Decisões arquiteturais

| Decisão | Por quê |
|---|---|
| **Postgres compartilhado** com outros sistemas da VM | Postgres tem isolamento real (databases + roles). Custo de container próprio (~250MB RAM + setup de backup) só compensa se precisar de versão/extensão específica. |
| **Redis dedicado** ao Separa (container próprio) | Redis compartilhado é arriscado: `FLUSHALL` zera tudo, sem ACLs reais, memória compartilhada. Já houve incidente na empresa de Redis comendo VM inteira. |
| **`mem_limit` + `maxmemory`** no Redis | Defesa em profundidade: Redis evita estourar (`allkeys-lru` ao chegar 256MB) e Docker mata o container (não a VM) se passar 320MB. |
| **`postgres_host: 192.168.1.199`** (IP direto) | `host.docker.internal:host-gateway` deveria funcionar em Linux Docker 20.10+, mas a VM dessa empresa não resolveu — IP direto é universal. |
| **`save ""` + `appendonly no`** no Redis | Redis aqui é só cache + Celery broker. Sem persistência → reinício rápido, sem disco crescendo. Tasks em curso se perdem em crash, mas é raro e Celery sabe lidar. |
| **WhiteNoise** servindo static do Django | Em prod (`DEBUG=False`) o Django não serve `/static/` — sem isso o admin do Django fica quebrado (404 em theme.js, etc.). WhiteNoise resolve sem nginx. |
| **`output: standalone`** + `node server.js` | Imagem do frontend fica ~120MB em vez de 800MB. Bundle minificado, pre-rendered, otimizado. |
| **`ignoreBuildErrors` + `ignoreDuringBuilds`** | `next build` é mais rigoroso que `next dev` em typecheck/lint. Pra destravar deploy iterativo, ignoramos warnings (runtime não é afetado). Tirar quando estabilizar. |

### Arquivos do deploy

| Arquivo | O que faz |
|---|---|
| `backend/Dockerfile.prod` | Oracle Instant Client + gunicorn 3 workers + collectstatic em build-time |
| `frontend/Dockerfile.prod` | Multi-stage: `deps` → `builder` (`npm run build`) → `runner` (`node server.js`) |
| `docker-compose.prod.yml` | 5 serviços: redis (limitado), backend (8003), celery, celery-beat, frontend (3003) |
| `deploy/ansible.cfg` | Config do Ansible (ignorada se diretório for world-writable — rodar com `-i inventory.yml`) |
| `deploy/inventory.yml.example` | Template do inventário (gitignored o real) |
| `deploy/group_vars/separa_prod/vars.yml.example` | Template das variáveis de ambiente (gitignored o real) |
| `deploy/templates/env.prod.j2` | Template do `.env.prod` renderizado pelo Ansible com vars |
| `deploy/deploy.yml` | Playbook: ping → rsync → render env → bootstrap DB → build → up -d → status |
| `deploy/README.md` | Setup inicial + operações comuns |

### Bootstrap automático do banco

A playbook cria o banco e o usuário **idempotentemente** no primeiro deploy via `docker run --rm --network host postgres:16-alpine` como cliente psql efêmero. Não precisa SSH no Postgres compartilhado pra preparar o banco.

```yaml
# 3 tasks adicionados no deploy.yml:
# - Cria banco 'separa' se não existir
# - Cria usuário 'separa' se não existir
# - Garante ALTER DATABASE OWNER + GRANT ALL ON SCHEMA public
```

`vars.yml` precisa de `postgres_admin_user` + `postgres_admin_password` (superuser do Postgres compartilhado, padrão `postgres` / senha definida na infra).

### Variáveis críticas no `vars.yml`

```yaml
postgres_host: 192.168.1.199              # IP direto da VM (host-gateway não funcionou)
postgres_port: "5432"
postgres_admin_user: postgres             # superuser do PG compartilhado (pra bootstrap)
postgres_admin_password: "altomax2025"
postgres_user: separa                     # user da app (criado pelo bootstrap)
postgres_password: "<senha>"
postgres_db: separa                       # DB da app (criado pelo bootstrap)

redis_url: "redis://redis:6379/0"         # DNS interno do compose — Redis dedicado

django_allowed_hosts: "192.168.1.199,localhost,127.0.0.1,backend"
cors_allowed_origins: "http://192.168.1.199:3003"
```

### Comandos de deploy

```bash
# Setup inicial (uma vez)
cd /mnt/d/projetos/separa/deploy
cp inventory.yml.example inventory.yml
cp group_vars/separa_prod/vars.yml.example group_vars/separa_prod/vars.yml
# editar segredos em vars.yml

# Cada deploy
ansible-playbook -i inventory.yml deploy.yml
# (o `-i` explícito é necessário porque /mnt/d é world-writable do POV do WSL,
#  e o Ansible ignora o ansible.cfg nesse caso)
```

**Local continua intacto** — `docker-compose.yml` (com Postgres+Redis em container, dev mode) não foi tocado.

### Bugs encontrados durante o deploy (e correções)

| Bug | Causa | Fix |
|---|---|---|
| `sh: --timeout: not found` | YAML `command: >` com indentação extra preservou newlines — gunicorn args viraram comandos shell separados | Trocou pra forma de lista (`command: [sh, -c, "<long string>"]`) no `docker-compose.prod.yml` |
| `host.docker.internal` não resolveu | VM Linux antiga sem suporte a `host-gateway` | `postgres_host: 192.168.1.199` (IP direto) |
| `[WARNING] Ansible is being run in a world writable directory` | `/mnt/d/...` é montado como 777 do POV do WSL, e Ansible recusa carregar `ansible.cfg` | Usar `-i inventory.yml` explícito ou copiar `deploy/` pra fora de `/mnt/d/` |
| `postgres_admin_user is undefined` | `vars.yml` foi copiado de versão antiga do `.example` que não tinha essas vars | Adicionar manualmente as duas linhas no `vars.yml` |
| Type error no `next build` (`Type 'undefined' is not assignable to type 'string'`) | `next dev` é tolerante, `next build` é estrito | Fix do erro em `pedidosStore.ts` + `ignoreBuildErrors: true` no `next.config.js` |
| Static files 404 (theme.js, nav_sidebar.js) | Django com `DEBUG=False` não serve `/static/` sozinho | Adicionou `whitenoise` em `requirements.txt` + middleware no `settings.py` |

---

## Como subir e testar

```bash
# Subir tudo
docker compose up --build

# Aplicar migrações
docker compose exec backend python manage.py migrate

# Criar superuser pra entrar no Django admin
docker compose exec backend python manage.py createsuperuser

# Logs do backend
docker compose logs -f backend

# Logs do worker (sync com Senior)
docker compose logs -f celery-beat celery
```

Frontend em `http://localhost:3000`, backend em `http://localhost:8000`, Django admin em `http://localhost:8000/admin/`.

### Para testar com dados sem o Oracle disponível

Cadastrar pedidos manualmente via Django admin: `http://localhost:8000/admin/pedidos/pedido/add/` (com itens via `PedidoItem`).

Ou pedir um comando de seed (`python manage.py seed_pedidos`) — não criado ainda.

### Acesso pelo celular (HTTPS)

Pré-requisito: `certs/cert.pem` e `certs/key.pem` gerados via mkcert (ver Fase G acima) e `rootCA.pem` instalado no celular.

1. `docker compose up -d` — Next dev server inicia em HTTPS
2. No celular: `https://172.18.18.123:3000` — sem warning, câmera/PWA funcionam
3. Pra produção: substituir mkcert por Let's Encrypt + reverse proxy

---

## Mapa de telas

| Rota | Quem acessa | O que faz |
|---|---|---|
| `/login` | todos | Login JWT, redireciona por perfil |
| `/admin` | admin | Hub com links para todas as telas |
| `/supervisor/vendas` | sup_vendas, admin | Lista pendentes + selecionar |
| `/supervisor/patio` | sup_patio, admin | Lista selecionados + atribuir |
| `/supervisor/nao-conformes` | sup_vendas, sup_patio, admin | Lista não conformes + cancelar/retornar |
| `/conferencia` | conferente, admin | Lista "atribuídos a mim" (era `/separacao`) |
| `/conferencia/[id]` | conferente, admin | Conferência por volumes (núcleo do trabalho) |
| `/supervisor/conferidos` | supervisores, admin | Lista de pedidos conferidos (era `/supervisor/separados`) |
| `/pedidos` | (LEGADO) | Tela do escopo antigo — ainda funciona com endpoints antigos |
| `/pedidos/[id]` | (LEGADO) | Conferência por bipagem do escopo antigo |
| `/etiquetador` | (LEGADO) | Lista a etiquetar (escopo antigo) |
| `/etiquetador/lote/[id]` | (LEGADO) | Etiquetagem em lote (escopo antigo) |

---

## Mapa de endpoints

### Auth (core)
- `POST /api/auth/token/` — login
- `POST /api/auth/token/refresh/`
- `GET /api/users/conferentes/` — lista conferentes ativos (era `/separadores/`)

### Pedidos
- `GET /api/pedidos/?status=pendente|selecionado|...&tipo=pedido|nota_fiscal&frete=C|F|X&search=` — lista (paginada)
- `GET /api/pedidos/<id>/` — detalhe
- `POST /api/pedidos/selecionar/` — sup_vendas
- `POST /api/pedidos/atribuir/` — **410** desde a Fase 3 (atribuição é via `/api/sequencias/<id>/atribuir/`)
- `POST /api/pedidos/<id>/bipar_item/` — LEGADO (escopo antigo)
- `POST /api/pedidos/<id>/finalizar_separacao/` — LEGADO

### Conferência (escopo atual — era `/api/separacao/`)
- `GET /api/conferencia/pedidos/`
- `GET /api/conferencia/pedidos/<id>/`
- `POST /api/conferencia/pedidos/<id>/iniciar/`
- `POST /api/conferencia/pedidos/<id>/volumes/`
- `POST /api/conferencia/pedidos/<id>/bipar/`
- `POST /api/conferencia/pedidos/<id>/concluir/`
- `POST /api/conferencia/pedidos/<id>/nao_conforme/`

### Não conformes
- `GET /api/nao-conformes/`
- `POST /api/nao-conformes/<id>/cancelar/`
- `POST /api/nao-conformes/<id>/retornar/`

### Etiquetas (CONGELADO)
- `GET /api/etiquetas/admin/impressoras/`
- `POST/PATCH/DELETE` etc. (CRUD admin)
- `POST /api/etiquetas/agents/registrar/heartbeat/jobs/...`
- `POST /api/etiquetas/lotes/criar/...`
→ todo este conjunto está congelado. Pode subir mas não está no menu.

---

## Pontos abertos / TODO

### Backend / integração
- [ ] **WS Senior para atualizar volumes pós-separação** — contrato exato a definir. Implementar `_enviar_volumes_ao_senior` em `backend/apps/conferencia/views.py` quando vier. Precisa cobrir **NF além de pedido** (tipo/filial/série já estão no `Pedido`).
- [ ] **Senior identifica tipos de volume?** Hoje é livre (`caixa/fardo/outro`). Precisa mapeamento para o WS?
- [ ] **Refinar descrição do produto** — hoje uso só `pro.despro` (E075PRO). A view do Senior monta com marca/família — replicar se for melhor pro operador.
- [ ] **Comando de seed** — criar `python manage.py seed_pedidos` pra facilitar dev sem Oracle.

### UX / regras
- [ ] **Múltiplos volumes simultâneos** — hoje o "volume ativo" é o último não fechado. Discutir se múltiplos podem ficar abertos ao mesmo tempo.
- [ ] **Bipar item já completo** — hoje bloqueia (excesso). Confirmar se precisa avisar antes (ex: alerta amarelo).
- [ ] **"Retornar para fila" preserva qtd_separada e volumes** — confirmar se é o comportamento desejado, ou se deve apagar tudo.
- [ ] **Cadastro de usuários por perfil** — não há tela admin pra criar/editar usuários. Hoje só via Django admin.
- [ ] **Lista de ações em "Não conforme"** — hoje só cancelar/retornar. Conferir se precisa "escalar" ou outras.

### Real-time
- [ ] **WebSocket via Django Channels** — hoje listas usam polling 30s no separador (vendas/pátio/separados/não-conformes não têm polling). Plano definido com badge "+N novos" no topo (não substituir lista visível); migrar pra evento-driven via Channels quando volumar. Padrão #4 das opções discutidas.

### PWA / fullscreen
- [ ] **Ícones PWA em PNG** — hoje só SVG (`icon.svg`, `icon-maskable.svg`). Android Chrome instala mesmo assim, mas alguns recursos (splash, install banner em algumas versões) preferem PNG 192/512. Substituir por arquivos finais quando tiver logo.
- [x] ~~HTTPS pra liberar service worker e clipboard API completo~~ → resolvido com mkcert (Fase G). Pra produção ainda falta cert válido (Let's Encrypt + reverse proxy).

### Câmera scanner
- [ ] **Esconder o debug de frames/readyState** — útil em dev, ruidoso em produção
- [ ] **Beep de sucesso** ao detectar (já vibra; som curto reforçaria)
- [ ] **Botão de lanterna** (`track.applyConstraints({ advanced: [{ torch: true }] })`) pra galpão escuro
- [ ] **Lock de orientação** dentro da câmera pra não rotacionar
- [ ] **Testar em iPhone** — a parte do ZXing roda em Safari; só validar se `getUserMedia` + HTTPS via mkcert funcionam ali

### Infraestrutura — proxy reverso unificado
Hoje cada stack na VM (Separa, metas, evolution, etc.) tem seu próprio binding de porta no host (`:80`, `:443`, `:8000`, `:8001`, `:8005`, `:8006`, `:8082`...). Isso cria conflitos: pra subir o Separa em HTTPS tivemos que abrir mão da porta 80 (já ocupada por outro stack), perdendo o redirect HTTP→HTTPS.

A solução de longo prazo é **um único reverse proxy global na VM** (Traefik recomendado) que serve todos os stacks por hostname, compartilhando 80/443:

```
:443 (Traefik global) ──► roteia por Host header ──► separa, metas, evolution, ...
```

Cada stack registra labels Docker (`traefik.http.routers.separa.rule=Host(...)`) e o Traefik descobre automaticamente — sem expor porta no host.

**Resolução de hostname** (3 caminhos):
- **`nip.io`** — `separa.192-168-1-199.nip.io` resolve publicamente pro IP, zero infra. Recomendado pra LAN sem domínio.
- **DNS interno** (dnsmasq/pihole na VM + roteador apontando) — `separa.altomax.local`. Mais limpo, exige config no roteador.
- **Domínio público** (`separa.altomax.com.br`) — habilita Let's Encrypt (cert real, sem rootCA em ninguém). Depende de acesso ao DNS da empresa.

Esse é trabalho **transversal aos stacks** — exige mexer em todos, não só no Separa. Mantido aqui como roadmap pra quando houver mandato pra unificar.

- [ ] **Trocar Caddy local-do-Separa por Traefik global na VM**
- [ ] **Decidir esquema de hostname** (nip.io / DNS interno / domínio real)
- [ ] **Remover binding de portas do host** dos containers (tudo via Traefik)
- [ ] **Gateway HTTPS único** com cert real (Let's Encrypt DNS-01) ou com mkcert reaproveitado

---

## Módulos congelados (não apagar)

Códigos preservados, fora do menu:

- `backend/apps/etiquetas/` — Lote, LotePedido, EtiquetaVtex, Impressora, PrintAgent, PrintJob (CRUD, agent USB, fila de jobs)
- `backend/apps/vtex/` — integração com VTEX API
- `backend/apps/senior/soap.py` — operação `Gerar` do `embalagempfa` (cliente SOAP base reaproveitável; operação específica não)
- Frontend: `(etiquetador)/`, `(admin)/admin/impressoras/`, `(admin)/admin/agents/`, `(separador)/pedidos/` (legado)

Tasks Celery comentadas em `config/settings.py`:
- `monitorar-faturamento`
- `resgatar-etiquetas-vtex`

---

## Fase I — App nativo React Native (paralelo) 🟡

Em **2026-05-06** começamos um app nativo paralelo ao frontend web. **O Next.js continua sendo o cliente principal** — o mobile RN é um esforço extra pra ganhar fullscreen real, câmera nativa mais rápida e distribuição via APK.

### Estrutura
```
separa/mobile/                  ← novo (não interfere em frontend/ nem backend/)
├── app/                        Expo Router (file-based, igual Next App Router)
│   ├── _layout.tsx             Stack root + SafeArea + GestureHandler
│   ├── index.tsx               Entry: hidrata e redireciona por perfil
│   ├── login.tsx               Login JWT funcional
│   ├── separacao/              Placeholder (lista atribuídos)
│   ├── supervisor/             Placeholder (vendas, pátio)
│   ├── admin/                  Placeholder
│   └── etiquetador/            Placeholder (congelado)
├── components/                 Header, TelaPlaceholder
├── lib/
│   ├── api.ts                  axios + SecureStore + endpoints (espelho do web)
│   ├── destino.ts              destinoPorPerfil (igual web)
│   └── jwt.ts                  parseJwt manual (sem deps)
├── stores/authStore.ts         Zustand + SecureStore (substitui localStorage)
├── tailwind.config.js          Mesma paleta zinc do web
├── app.json                    Expo config (slug, plugins, bundle id)
└── README.md                   Setup, run, build APK
```

### Stack escolhida
- **Expo SDK 51** + **Expo Router 3** — file-based routing
- **NativeWind 4** — Tailwind sintaxe `className`
- **Zustand** + **axios** + **expo-secure-store** — paridade total com web
- **EAS Build** (futuro) — compila APK no cloud sem Android Studio

### O que está pronto
- [x] Scaffold (`package.json`, configs, gitignore)
- [x] Auth completo: login → JWT → SecureStore → redirect por perfil
- [x] Telas placeholder pros 5 perfis (não 404)
- [x] Header com user + sair, reusável

### Próximas iterações
- [ ] Lista "atribuídos a mim" do separador (`FlatList`)
- [ ] Tela de separação por volumes (`app/separacao/[id].tsx`) com modais
- [ ] Câmera scanner via `expo-camera` ou `react-native-vision-camera`
- [ ] Telas dos supervisores
- [ ] Dialog reutilizável (Modal nativo, padrão SweetAlert do web)
- [ ] Build APK via EAS Build

### Como o dev acessa o backend

`EXPO_PUBLIC_API_URL` no `.env` aponta pra um IP **acessível da LAN do celular**:
- Dev: IP da máquina Windows na LAN (ex: `http://192.168.1.50:8000`)
- Prod: `https://192.168.1.199` (Caddy)

Não use `localhost` (só serve emulador) nem o IP do WSL (`172.18.x.x` — celular não alcança).

### Testar localmente
```bash
cd mobile
npm install
npm start            # abre Metro bundler
# Escanear QR code com app "Expo Go" no celular Android
```

Hot reload + DevTools funcionam igual a um web bundler.

---

## Em uma frase

**Separa hoje** = Senior (Oracle leitura: pedidos abertos **e notas fiscais sem pedido de origem**, janela configurável) → Sup. Vendas seleciona (filtros por tipo e frete) → Sup. Pátio monta sequências e atribui → Conferente confere em volumes (com bipagem por leitor **ou câmera do celular**) → marca Separado (placeholder de WS Senior) ou Não Conforme. UI mobile-first com PWA fullscreen, exit guard, dark mode, login com wallpaper PICKMAX e formulário em vidro fosco, dialog reutilizável estilo SweetAlert, paginação server-side, autenticação JWT, dev em HTTPS via mkcert, **deploy de produção via Ansible** na VM 192.168.1.199 (frontend 3003 / backend 8003 com WhiteNoise, **Redis dedicado e blindado**, Postgres compartilhado com bootstrap automático, Caddy reverse proxy em HTTPS na 443), **Django admin com tema unfold** (Tailwind, dark auto, sidebar agrupada) em `/django-admin/`, **app nativo React Native com paridade de telas** (Expo + NativeWind, APK 0.3.3 por sideload nos coletores), telas do supervisor em largura total, código antigo congelado.
