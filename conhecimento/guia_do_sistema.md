# Guia do Sistema de Gerenciamento de Solicitações da Ferramentaria

Este guia descreve como funciona o sistema web de solicitações da ferramentaria metalmecânica:
perfis de usuário, ciclo de vida de uma solicitação, regras de prioridade, roteiro de processos,
anexos, notificações e relatórios.

## Visão geral

O sistema substitui o controle por papel e planilha dos pedidos de fabricação de peças. Um pedido é
chamado de solicitação. Cada solicitação identifica a peça pelo número do desenho técnico, informa a
quantidade, o prazo e a prioridade, e tem um roteiro: a sequência de processos de fabricação pela qual
a peça passa (por exemplo, torno, depois fresa, depois retífica).

## Perfis de usuário

### Solicitante
Abre pedidos de peças e acompanha o andamento. Um solicitante só enxerga as próprias solicitações.

- Abrir uma solicitação: no Dashboard, clique em "+ adicionar tarefa". Informe a descrição da peça, o
  número do desenho, a quantidade, a prioridade e o prazo.
- Montar o roteiro: ainda no cadastro, escolha os processos na ordem em que a peça vai passar
  (ex.: torno → fresa → torno) e, se souber, o operador de cada etapa. O roteiro também pode ser
  ajustado depois, na página da solicitação.
- Anexar desenhos: envie o desenho técnico em PDF ou imagem. Ele pode ser visto no próprio site, sem
  download.
- Acompanhar: em Solicitações, o selo colorido mostra se a peça está a fazer, em progresso ou
  completa. Abra a peça para ver o roteiro e o histórico completo.
- Cancelar: enquanto a peça não estiver concluída, use "Cancelar solicitação" na página dela. Os
  operadores envolvidos são avisados.

### Operador
Executa as etapas do roteiro na ordem de prioridade. O operador não abre solicitações.

- Ver o que fazer: a tela Tarefas lista só a etapa da vez de cada peça atribuída a você, já ordenada
  por prioridade e prazo. Desmarque "Apenas minhas etapas" para ver a fila completa.
- Iniciar e concluir: clique em "Iniciar" ao começar e em "Concluir" ao terminar. A etapa seguinte do
  roteiro só libera depois que a anterior é concluída.
- Consultar o desenho: abra a peça pelo nome para ver os desenhos anexados e as observações do
  solicitante.
- Notificações: o operador recebe um aviso quando é incluído em uma solicitação e quando uma peça em
  que trabalha é cancelada. O sino mostra quantos avisos não foram lidos.

### Administrador
Cadastra usuários e processos, acompanha tudo e gera relatórios.

- Usuários: em Usuários, cadastre pessoas com o perfil certo. Quem já tem registros não pode ser
  excluído, só desativado; a desativação vale na hora.
- Tipos de processo: cadastre os processos da ferramentaria (torno, fresa, retífica...). Um tipo já
  usado em roteiros só pode ser desativado.
- Roteiros: o administrador pode editar qualquer solicitação: adicionar, reordenar, atribuir e remover
  etapas pendentes.
- Exclusão permanente: só o administrador pode excluir uma solicitação de vez, junto com etapas,
  histórico e anexos. Os demais usuários apenas cancelam.
- Relatórios: filtre por período, status e operador. Dá para imprimir ou baixar em Excel.
- Indicadores: o Dashboard do administrador mostra as peças em atraso, as que vencem na semana, as
  etapas sem operador e o OTD dos últimos 30 dias.

## Campos de uma solicitação

- Número do desenho: obrigatório, até 50 caracteres.
- Descrição da peça: opcional, até 1000 caracteres.
- Quantidade: obrigatória, número inteiro de 1 a 10.000 peças.
- Prazo: obrigatório, uma data.
- Prioridade: urgente, alta, normal ou baixa. Se não for informada, fica normal.
- Observações: opcional, até 1000 caracteres (material, revisão, tratamento, acabamento).
- Roteiro: lista opcional de etapas, no máximo 50, cada uma com um tipo de processo e, se quiser, um
  operador.

## Status da solicitação

- A fazer (aberta): solicitação aberta, nenhuma etapa iniciada.
- Em progresso (em andamento): pelo menos uma etapa do roteiro já começou.
- Completo (concluída): todas as etapas foram concluídas; a peça está pronta.
- Cancelada: encerrada antes de ficar pronta. Fica no histórico.

Solicitações concluídas ou canceladas não podem mais ser editadas nem receber anexos.

## Status das etapas do roteiro

- Pendente: ainda não começou.
- Em andamento: o operador clicou em Iniciar.
- Concluído: o operador clicou em Concluir. Pode registrar uma observação ao concluir.
- Cancelado: a solicitação foi cancelada antes de a etapa terminar.

As etapas seguem a ordem do roteiro: uma etapa só pode ser iniciada depois que a anterior for
concluída. Quando a última etapa é concluída, a solicitação passa a Completo automaticamente.

## Prioridade e ordem da fila

As listas são ordenadas pela prioridade (Urgente, Alta, Normal, Baixa) e, dentro da mesma prioridade,
pelo prazo mais próximo. Em caso de empate, vem primeiro a solicitação aberta há mais tempo. Mudar a
prioridade de uma solicitação reordena a fila na hora e fica registrado no histórico.

## Atraso e On-Time Delivery (OTD)

Uma solicitação está em atraso quando ainda está aberta ou em andamento e o prazo já passou.
O OTD (On-Time Delivery) é a porcentagem de peças concluídas dentro do prazo, ou seja, concluídas até
a data do prazo.

## Anexos

Formatos aceitos: PDF, PNG, JPG, JPEG, TIF, TIFF, DWG, DXF, STEP, STP, IGES e IGS. Tamanho máximo de
20 MB por arquivo. Só quem criou a solicitação ou um administrador pode anexar e remover arquivos.
Quem pode ver a solicitação pode baixar os anexos.

## Histórico

Toda mudança de status da solicitação e de cada etapa fica registrada com data, hora e usuário, além
das mudanças de prioridade. O histórico aparece na página da peça.

## Notificações

O sistema avisa os operadores quando recebem uma etapa em uma nova solicitação, e avisa operadores e
solicitante quando uma solicitação é cancelada ou concluída.

## Dúvidas comuns

- Esqueci a senha: peça a um administrador para definir uma nova em Usuários → Editar. Depois, troque-a
  em Configurações.
- Minha etapa não aparece em Tarefas: a etapa só entra na fila quando chega a vez dela no roteiro e
  quando está atribuída a você. Confira a peça e o filtro "Apenas minhas etapas".
- Como uso o site no celular: abra o mesmo endereço no navegador do celular. O menu fica nas abas de
  baixo; o restante está em "Mais".
- Modo noturno: em Configurações, escolha Claro, Escuro ou Automático.

## Assistente de IA (Telegram e chat)

Além do site, existe um assistente de IA que atende pelo Telegram e por um chat web. Ele abre
solicitações a partir do desenho enviado (lendo o carimbo), consulta o andamento das solicitações e
tira dúvidas sobre o uso do sistema. Antes de abrir uma solicitação, o assistente mostra um resumo e
só cria depois que o usuário confirma. O assistente não cancela, não exclui e não edita solicitações:
essas ações são feitas no site.
