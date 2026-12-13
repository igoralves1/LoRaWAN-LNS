---
title: "LoRaWAN Ponta a Ponta com The Things Network e AWS IoT Core"
subtitle: "De um Sensor Emulado até a Nuvem — Tutorial Completo para Iniciantes — Versão 2 (V2)"
author: "Igor Alves"
date: "Versão 2 (V2) — 3 de agosto de 2026"
lang: pt-BR
---

# Sumário

**Parte I — Entendendo**

1. O Que Você Vai Construir
2. LoRaWAN Explicado do Zero
3. Os Quatro Papéis em Toda Rede LoRaWAN
4. Chaves, Identificadores e o Procedimento de Join
5. O Que É Real e o Que É Simulado Aqui

**Parte II — The Things Network**

6. Criando Sua Conta Gratuita na TTN
7. Registrando o Gateway Virtual
8. Criando a Aplicação
9. Registrando o Dispositivo Final Simulado
10. Escrevendo o Payload Formatter

**Parte III — O Sensor Emulado**

11. Instalando o Simulador
12. Executando Seu Primeiro Uplink
13. Lendo a Aba Live Data
14. Anatomia dos Quadros Que Você Acabou de Enviar

**Parte IV — AWS IoT Core**

15. Como a TTN e o AWS IoT Core São Conectados
16. Preparando o AWS IoT Core
17. Criando a Chave de API MQTT da TTN
18. Executando a Ponte
19. Verificando os Dados no AWS IoT Core
20. Fazendo Algo Com os Dados

**Parte V — Indo Além**

21. Downlinks: Enviando Comandos de Volta ao Dispositivo
22. Solução de Problemas
23. Uso Justo e Segurança
24. Referência de Comandos
25. Glossário
26. Referências

```{=openxml}
<w:p><w:r><w:br w:type="page"/></w:r></w:p>
```

# Parte I — Entendendo

# 1. O Que Você Vai Construir

Ao final deste tutorial, um sensor de temperatura simulado no seu computador estará
enviando quadros LoRaWAN criptografados para a The Things Network, e essas medições
chegarão à sua conta do AWS IoT Core, de onde você poderá encaminhá-las para um
banco de dados, um painel ou um alarme.

Você não precisa de hardware de rádio, nem de gateway, nem de sensor. Você precisa
de um computador, de uma conta gratuita na The Things Network e de uma conta AWS.
Todo o resto deste tutorial é software que você executará localmente.

O caminho completo percorrido por uma medição é este:

    [1] Sensor simulado            lê 23,34 °C e empacota em 5 bytes
         |
         |  Quadro LoRaWAN: criptografado com a AppSKey, assinado com um MIC
         v
    [2] Gateway virtual            embrulha o quadro em JSON
         |
         |  Protocolo Semtech UDP packet forwarder, porta 1700
         v
    [3] The Things Network         confere o MIC, descriptografa o payload,
         |                         executa o payload formatter
         |  MQTT sobre TLS, porta 8883
         v
    [4] Ponte no seu computador    remodela o JSON e o republica
         |
         |  MQTT sobre TLS mútuo, porta 8883, certificado cliente X.509
         v
    [5] AWS IoT Core               tópico lorawan/<device-id>/uplink
         |
         v
    [6] Regras, bancos de dados, alarmes, painéis

As etapas 1 e 2 são simuladas. As etapas 3, 4, 5 e 6 são exatamente o que uma
implantação comercial utiliza. Esse é o objetivo deste tutorial: tudo acima do rádio
é real, de modo que o aprendizado se transfere diretamente para hardware físico
depois.

**Uma observação sobre a diferença em relação à Versão 1.** A V1 deste guia tratava
do The Things Stack Cloud, que exige cartão de crédito, e parava no servidor de
rede. A V2 usa a The Things Network Community Edition, que é gratuita e dispensa
cartão, emprega um dispositivo totalmente emulado em vez de hardware e prossegue
até o AWS IoT Core.

# 2. LoRaWAN Explicado do Zero

## 2.1 O problema que o LoRaWAN resolve

Imagine um hidrômetro num subsolo, uma sonda de solo numa lavoura ou um sensor de
vaga sob o asfalto. Cada um deve funcionar por anos com uma bateria pequena, enviar
alguns bytes de vez em quando e custar quase nada. O Wi-Fi consome energia demais.
Um modem celular custa caro e esgota a bateria. O Bluetooth não alcança longe o
bastante.

O LoRaWAN foi projetado exatamente para isso: quantidades muito pequenas de dados,
enviadas com pouca frequência, a vários quilômetros de distância, por dispositivos
que passam quase todo o tempo dormindo e custam poucos dólares.

O compromisso é severo e precisa ser compreendido antes de qualquer outra coisa. Um
dispositivo LoRaWAN normalmente envia **de dez a cinquenta bytes**, talvez **uma vez
a cada quinze minutos**, a uma taxa entre **250 bits e 50 kilobits por segundo**.
Não é erro de digitação: um único uplink pode ocupar o ar por mais de um segundo, e
uma fotografia levaria dias para ser transmitida. LoRaWAN não é internet lenta. É um
sistema de telemetria para números.

## 2.2 LoRa não é LoRaWAN

Esses dois nomes são constantemente confundidos, e distingui-los torna tudo o mais
mais claro.

**LoRa** é uma técnica de modulação de rádio, de propriedade da Semtech. É a camada
física: como os bits viram ondas de rádio. Seu truque é o *chirp spread spectrum*,
em que cada símbolo é um tom que varre a faixa. Um receptor consegue recuperar esse
chirp mesmo quando ele está mais fraco que o ruído de fundo, e é por isso que o LoRa
alcança tão longe.

**LoRaWAN** é o protocolo construído sobre o LoRa, especificado pela LoRa Alliance.
Ele define endereçamento, criptografia, confirmações, o procedimento de join e como
gateways e servidores cooperam.

Uma analogia: o LoRa é a sinalização elétrica num cabo Ethernet, enquanto o LoRaWAN
é o TCP/IP. Este tutorial simula a parte LoRa e implementa fielmente a parte LoRaWAN.

## 2.3 Spreading factor, ou por que alcance custa tempo

O LoRa permite ao dispositivo escolher um **spreading factor** (fator de
espalhamento) entre SF7 e SF12. Um fator maior espalha cada bit por mais chirps,
tornando o sinal mais fácil de recuperar em meio ao ruído, de modo que o alcance
cresce — e a transmissão demora mais.

| Spreading factor | Alcance relativo | Tempo para enviar 12 bytes | Taxa (125 kHz) |
| --- | --- | --- | --- |
| SF7 | menor | cerca de 60 ms | 5470 bit/s |
| SF9 | médio | cerca de 200 ms | 1760 bit/s |
| SF12 | maior | cerca de 1400 ms | 250 bit/s |

Um dispositivo em SF12 consome aproximadamente vinte vezes mais tempo de ar — e,
portanto, cerca de vinte vezes mais bateria — do que o mesmo dispositivo em SF7. Por
isso as redes LoRaWAN executam o **ADR (Adaptive Data Rate)**: a rede observa a
qualidade do sinal dos seus uplinks e instrui o dispositivo a usar o spreading
factor mais rápido que ainda funcione de forma confiável. Nosso simulador declara
SF7, que é o que um dispositivo próximo a um gateway usaria.

## 2.4 Frequências, regiões e ciclo de trabalho

O LoRaWAN usa faixas sub-GHz isentas de licença, e elas diferem conforme o país.
Você precisa escolher o **plano de frequências** correto, e o mesmo plano deve estar
configurado no dispositivo, no gateway e no servidor de rede.

| Região | Plano de frequências | Cluster TTN |
| --- | --- | --- |
| Europa | EU868 (863–870 MHz) | eu1 |
| Estados Unidos, Canadá | US915, sub-banda 2 | nam1 |
| Brasil, Austrália | AU915, sub-banda 2 | nam1 (Brasil) ou au1 |
| Maior parte da Ásia | AS923 | au1 ou eu1 |

Como essas faixas são compartilhadas por todos, os reguladores limitam por quanto
tempo um transmissor pode ocupá-las. Na Europa a regra é um **ciclo de trabalho de
1 %**: após transmitir por um segundo, o dispositivo deve permanecer em silêncio
naquela sub-banda por 99 segundos. Isso é imposto por lei e pela rede. É a razão
pela qual dispositivos LoRaWAN transmitem raramente e pela qual downlinks são
preciosos: o *gateway* também é limitado por ciclo de trabalho, de modo que uma rede
que envia muitos comandos rapidamente esgota o tempo de ar permitido.

> **No Brasil**, a faixa utilizada é a AU915 (915–928 MHz), regulamentada pela
> Anatel para equipamentos de radiação restrita. Não há limite de ciclo de trabalho
> como na Europa, mas há limite de tempo de permanência por canal (*dwell time*).

## 2.5 Classes de dispositivo

| Classe | Comportamento de escuta | Bateria | Uso típico |
| --- | --- | --- | --- |
| **A** | Abre duas janelas curtas de recepção, 1 s e 2 s após cada uplink, e no resto do tempo fica surda | Anos | Quase tudo |
| **B** | Classe A mais janelas agendadas, sincronizadas por beacons | Meses | Dispositivos que precisam de comandos previsíveis |
| **C** | Escuta continuamente, exceto ao transmitir | Rede elétrica | Atuadores, iluminação pública |

Quase todos os dispositivos reais são Classe A, inclusive o que você vai simular. A
consequência é importante e costuma surpreender iniciantes: **você não pode enviar
um comando a um dispositivo Classe A quando quiser.** O servidor precisa esperar o
dispositivo falar primeiro e então responder dentro de uma janela de um segundo. Um
downlink enfileirado agora pode ser entregue somente daqui a quinze minutos.

# 3. Os Quatro Papéis em Toda Rede LoRaWAN

Todo sistema LoRaWAN, de um projeto caseiro a uma implantação nacional de
concessionária, contém os mesmos quatro papéis.

**O dispositivo final** é o sensor. Ele guarda as chaves criptográficas, faz uma
medição, empacota-a em bytes e transmite. Não tem endereço IP, não sabe qual gateway
o ouvirá e não mantém conexão permanente com nada.

**O gateway** é um posto de escuta. Ele demodula todo quadro LoRa que ouve, aplica
carimbo de tempo e o encaminha pela internet ao servidor de rede. Um gateway não
descriptografa nada e não sabe a qual aplicação um quadro pertence. Ele é
deliberadamente burro, e é por isso que gateways são baratos e que um dispositivo
não fica preso a nenhum deles.

**O Servidor de Rede (LNS)** é o cérebro. Recebe quadros de todos os gateways,
descarta duplicatas quando vários gateways ouviram a mesma transmissão, verifica o
MIC para confirmar a autenticidade, gerencia contadores de quadro para bloquear
repetições, executa o ADR, conduz o procedimento de join e decide quando e por qual
gateway enviar um downlink.

**O Servidor de Aplicação** descriptografa o payload da aplicação, executa seu
payload formatter para transformar bytes em JSON e entrega o resultado via MQTT,
webhooks ou armazenamento. Na The Things Network, o Servidor de Rede e o Servidor de
Aplicação fazem parte do mesmo produto, o The Things Stack, e por isso o console os
apresenta juntos.

Essa divisão explica um fato que confunde muitos iniciantes: **o dono do gateway não
consegue ler seus dados.** A criptografia do payload é ponta a ponta, entre o
dispositivo e o Servidor de Aplicação. Passar seu dispositivo pelo gateway de um
desconhecido é seguro, e é precisamente sobre isso que a rede comunitária é
construída.

# 4. Chaves, Identificadores e o Procedimento de Join

## 4.1 As três coisas com que um dispositivo nasce

Um dispositivo OTAA é provisionado com exatamente três valores.

| Valor | Tamanho | O que é |
| --- | --- | --- |
| **DevEUI** | 8 bytes | Número de série globalmente único do dispositivo, como um endereço MAC |
| **JoinEUI** (nome antigo: AppEUI) | 8 bytes | Identifica o join server dono do dispositivo. Na TTN, tudo zero funciona |
| **AppKey** | 16 bytes | O segredo raiz. Todo o resto é derivado dele. Nunca deve sair do dispositivo nem do servidor de rede |

## 4.2 O que acontece durante um join

1. O dispositivo envia um **Join-Request**, contendo o JoinEUI, o DevEUI e um
   **DevNonce** — um contador que aumenta a cada tentativa. A mensagem é assinada com
   a AppKey, mas não criptografada; quem estiver escutando enxerga o DevEUI.
2. A rede procura o DevEUI, encontra a AppKey correspondente e verifica a assinatura.
   Uma AppKey errada interrompe o processo aqui, silenciosamente.
3. A rede confere que aquele DevNonce nunca foi usado antes. Isso impede que um
   atacante grave um join e o repita depois. Também explica um erro frequente de
   iniciantes: se você reiniciar um simulador que zera o DevNonce, a rede rejeitará o
   join como repetição.
4. A rede responde com um **Join-Accept**, contendo seu próprio **AppNonce**, um
   **NetID** e um **DevAddr** recém-alocado — um endereço curto de 4 bytes usado
   dali em diante no lugar do longo DevEUI.
5. Ambos os lados então derivam duas chaves de sessão a partir da AppKey e dos dois
   nonces:
   * a **NwkSKey**, compartilhada com o servidor de rede, usada para assinar cada
     quadro;
   * a **AppSKey**, compartilhada com o servidor de aplicação, usada para
     criptografar o payload.

A AppKey em si nunca é transmitida. Como um novo DevNonce produz novas chaves de
sessão, cada join cria uma sessão inédita. Essa é a vantagem de segurança do OTAA
sobre o ABP, no qual as chaves de sessão são gravadas de fábrica e nunca mudam.

## 4.3 O que trafega num uplink normal

Depois do join, um quadro de dados tem esta forma:

    MHDR | DevAddr | FCtrl | FCnt | FPort | FRMPayload (criptografado) | MIC
     1B  |   4B    |  1B   |  2B  |  1B   |        0-242 bytes         | 4B

* **DevAddr** — o endereço curto da sessão, não o DevEUI. Uplinks não revelam a
  identidade permanente do dispositivo.
* **FCnt** — o contador de quadros, incrementado a cada uplink. A rede rejeita um
  contador que se repita ou retroceda, e é isso que derrota ataques de repetição.
* **FPort** — um número de porta de aplicação, de 1 a 223, que permite a um mesmo
  dispositivo enviar vários tipos de mensagem. A porta 0 é reservada para comandos
  MAC da rede.
* **FRMPayload** — seus dados, criptografados com a AppSKey.
* **MIC** — quatro bytes de AES-CMAC sobre todo o quadro, com a NwkSKey. Prova que o
  quadro é autêntico e não foi modificado.

Repare em quão pouco há de sobrecarga: treze bytes de cabeçalho e assinatura. Essa
frugalidade é o projeto inteiro.

# 5. O Que É Real e o Que É Simulado Aqui

Iniciantes costumam ser orientados a "simular um uplink" pelo console da TTN. Esse
botão existe e é útil, mas injeta um payload diretamente no Servidor de Aplicação,
pulando o rádio, o join, a criptografia e o servidor de rede por completo. Você vê
dados aparecerem, mas não aprende nada sobre LoRaWAN.

Este tutorial segue o caminho mais difícil e muito mais instrutivo.

| Camada | Neste tutorial | Observações |
| --- | --- | --- |
| Modulação de rádio | **Simulada** | Não há chip LoRa; os quadros são entregues ao gateway por software |
| Metadados de rádio (RSSI, SNR, frequência) | **Simulados** | Valores plausíveis são gerados |
| Construção do quadro LoRaWAN | **Real** | MHDR, FCnt, FPort e payload criptografado genuínos |
| MIC e criptografia do payload | **Real** | AES-128 exatamente como a especificação exige |
| Join OTAA e derivação de chaves | **Real** | Uma verdadeira troca Join-Request / Join-Accept |
| Protocolo de gateway | **Real** | Semtech UDP packet forwarder, o mesmo dos gateways físicos |
| Servidor de rede | **Real** | The Things Network, infraestrutura de produção |
| Payload formatter | **Real** | Executa nos servidores da TTN |
| Integração MQTT | **Real** | O broker MQTT público da TTN |
| AWS IoT Core | **Real** | Sua própria conta AWS, com TLS mútuo |

Em outras palavras: a The Things Network não consegue distinguir seu dispositivo
simulado de um físico. Ela verifica MICs reais e descriptografa texto cifrado real.
Se mais adiante você comprar um sensor físico, não mudará nada nas Partes II, IV e V
deste tutorial.

```{=openxml}
<w:p><w:r><w:br w:type="page"/></w:r></w:p>
```

# Parte II — The Things Network

# 6. Criando Sua Conta Gratuita na TTN

A The Things Network Community Edition é gratuita, não exige cartão de crédito e
executa o mesmo software do produto comercial. É financiada pela The Things
Industries e regida por uma política de uso justo descrita na Seção 23.

**Passo 1.** Abra <https://www.thethingsnetwork.org/> e escolha **Sign up**, ou vá
diretamente ao serviço de contas em <https://account.thethingsnetwork.org/>.

**Passo 2.** Crie uma conta *The Things ID* com seu e-mail, um nome de usuário e uma
senha. O nome de usuário passa a fazer parte da sua identidade na rede, então
escolha algo duradouro.

**Passo 3.** Confirme seu endereço de e-mail clicando no link que chegará à sua
caixa de entrada. Enquanto não fizer isso, o console se recusará a criar gateways ou
aplicações.

**Passo 4.** Abra o console em <https://console.cloud.thethings.network> e escolha
seu **cluster**. É a implantação regional que hospedará seus dados:

| Cluster | Região atendida | Nome do host |
| --- | --- | --- |
| **eu1** | Europa, África, maior parte da Ásia | eu1.cloud.thethings.network |
| **nam1** | América do Norte e do Sul | nam1.cloud.thethings.network |
| **au1** | Austrália, Nova Zelândia, partes da Ásia | au1.cloud.thethings.network |

Seu login funciona nos três, mas gateways, aplicações e dispositivos pertencem a um
único cluster. **Anote qual cluster você escolheu** — ele aparece em todo nome de
host e em todo tópico MQTT no restante deste tutorial. Se estiver no Brasil, `nam1`
é a escolha natural; como o dispositivo é simulado e nenhuma regulamentação de rádio
se aplica, `eu1` também funcionaria.

**Passo 5.** Aceite os termos da Community Edition quando solicitado. Você agora tem
um servidor de rede LoRaWAN gratuito e de nível de produção.

# 7. Registrando o Gateway Virtual

Mesmo que nosso gateway não tenha rádio, ele precisa ser registrado. Por dois
motivos: a rede só encaminha downlinks — inclusive o Join-Accept, sem o qual nada
funciona — a um gateway que ela reconheça, e o console oferece uma visão ao vivo do
tráfego que seu simulador produz.

**Passo 1.** No console, abra **Gateways** e depois **Register gateway**.

**Passo 2.** Preencha o formulário:

| Campo | Valor | Explicação |
| --- | --- | --- |
| **Gateway EUI** | `B827EBFFFE000001` | Quaisquer 16 dígitos hexadecimais. Gateways reais derivam esse valor do MAC Ethernet; o prefixo `B827EB` pertence à Raspberry Pi, base da maioria dos gateways caseiros. Se o console disser que o EUI já existe, mude os últimos dígitos |
| **Gateway ID** | preenchido automaticamente | Um nome em minúsculas, único em toda a rede |
| **Gateway name** | `Virtual Gateway` | Texto livre, para sua própria referência |
| **Frequency plan** | ex.: *Europe 863-870 MHz (SF9 for RX2 - recommended)* | Deve coincidir com `TTN_FREQUENCY_PLAN` no arquivo de configuração |
| **Require authenticated connection** | **deixe desmarcado** | Nosso simulador usa o protocolo UDP simples, que não tem autenticação. Marcar isso recusaria seu tráfego |
| **Generate API key** | não é necessário | Usada apenas por gateways LoRa Basics Station |

**Passo 3.** Clique em **Register gateway**. Anote o EUI escolhido: ele vai para
`GATEWAY_EUI` na Seção 11.

> **Por que UDP sem autenticação é aceitável aqui.** O protocolo Semtech UDP é
> anterior às práticas modernas de segurança e identifica um gateway apenas pelo
> EUI. Implantações reais devem preferir o LoRa Basics Station, que usa TLS e chave
> de API. Para um gateway simulado transportando medições simuladas, o UDP é o nível
> adequado de complexidade — mas não trafegue dados reais de negócio por ele.

# 8. Criando a Aplicação

Uma **aplicação** agrupa dispositivos que pertencem ao mesmo contexto e é dona das
integrações que entregam os dados deles. Uma aplicação pode conter milhares de
dispositivos.

**Passo 1.** Abra **Applications** e depois **Create application**.

**Passo 2.** Defina o **Application ID**, por exemplo `lorawan-aws-tutorial`. Ele
deve ser minúsculo, pode conter hifens e precisa ser único em toda a rede
comunitária — portanto `test` ou `demo` serão recusados. Esse ID fará parte do seu
nome de usuário MQTT mais adiante, então escolha com cuidado.

**Passo 3.** Opcionalmente adicione nome e descrição e clique em **Create
application**.

# 9. Registrando o Dispositivo Final Simulado

**Passo 1.** Dentro da sua aplicação, abra **End devices** e depois **Register end
device**.

**Passo 2.** Escolha **Enter end device specifics manually**. A opção do repositório
de dispositivos serve para hardware comercial real, que não é o nosso caso.

**Passo 3.** Preencha as configurações de ativação e perfil:

| Campo | Valor | Por quê |
| --- | --- | --- |
| **Frequency plan** | o mesmo dado ao gateway | Dispositivo, gateway e servidor precisam concordar |
| **LoRaWAN version** | **LoRaWAN Specification 1.0.3** | A versão que nosso simulador implementa |
| **Regional Parameters version** | **RP001 Regional Parameters 1.0.3 revision A** | Compatível com a versão MAC |
| **Activation mode** | **Over the air activation (OTAA)** | Gera chaves de sessão novas a cada join |
| **Additional settings → Class** | Classe A | O padrão |

**Passo 4.** Forneça os identificadores:

* **JoinEUI**: informe `0000000000000000` e clique em **Confirm**. Tudo zero é aceito
  na TTN e significa "sem join server externo".
* **DevEUI**: clique em **Generate** para que a TTN aloque um do próprio bloco. Usar
  um DevEUI gerado evita colisão com um dispositivo real.
* **AppKey**: clique em **Generate**. Este é o segredo raiz; trate-o como uma senha.
* **End device ID**: um nome em minúsculas, como `simulated-sensor-01`. É esse nome
  que aparecerá no seu tópico do AWS IoT.

**Passo 5.** Clique em **Register end device**.

**Passo 6.** Na página **Overview** do dispositivo, copie o **DevEUI**, o **JoinEUI**
e a **AppKey**. Use os botões de copiar em vez de redigitar: um único dígito
hexadecimal errado provoca falha de join sem nenhuma mensagem de erro útil em lugar
algum.

> **O erro mais comum de iniciante.** O console mostra esses valores com o byte mais
> significativo primeiro, mas eles trafegam pelo ar com o menos significativo
> primeiro. Nosso simulador faz essa inversão para você, então cole exatamente o que
> o console exibe e não altere nada.

# 10. Escrevendo o Payload Formatter

Nosso sensor envia cinco bytes. Sem ajuda, o console e todas as integrações
mostrarão apenas base64, como `CR43DkI=`. Um **payload formatter** é uma pequena
função JavaScript, executada nos servidores da TTN, que transforma esses bytes em
campos nomeados.

**Passo 1.** Na sua aplicação, abra **Payload formatters** e depois **Uplink**.

**Passo 2.** Escolha **Custom JavaScript formatter**.

**Passo 3.** Cole o conteúdo de `simulator/payload_formatter.js` deste repositório.
Seu núcleo é:

```javascript
function decodeUplink(input) {
  var bytes = input.bytes;

  // Complemento de dois: valores acima de 0x7FFF são temperaturas negativas.
  var rawTemperature = (bytes[0] << 8) | bytes[1];
  if (rawTemperature & 0x8000) { rawTemperature -= 0x10000; }

  return {
    data: {
      temperature: rawTemperature / 100,        // graus Celsius
      humidity: bytes[2],                       // por cento
      battery: (bytes[3] << 8) | bytes[4]       // milivolts
    },
    warnings: [],
    errors: []
  };
}
```

Os cinco bytes estão dispostos assim:

| Bytes | Campo | Codificação | Exemplo `091E370E42` |
| --- | --- | --- | --- |
| 0–1 | temperatura | 16 bits com sinal, centésimos de grau | `0x091E` = 2334 → 23,34 °C |
| 2 | umidade | 8 bits sem sinal, por cento | `0x37` = 55 → 55 % |
| 3–4 | bateria | 16 bits sem sinal, milivolts | `0x0E42` = 3650 → 3650 mV |

**Passo 4.** Use o painel **Test**: informe a cadeia de bytes `09 1E 37 0E 42` e
confirme que a saída mostra 23,34, 55 e 3650. Testar aqui, antes de qualquer
dispositivo estar rodando, poupa muita confusão depois.

**Passo 5.** Clique em **Save changes**.

> **Por que não enviar JSON direto?** `{"temperature":23.34,"humidity":55,
> "battery":3650}` ocupa 48 bytes contra os nossos 5. Em SF12, esses 48 bytes levam
> cerca de 2,6 segundos de tempo de ar em vez de 0,4, esgotando o ciclo de trabalho
> legal aproximadamente seis vezes mais rápido e drenando a bateria na mesma
> proporção. Empacotar bytes à mão não é otimização prematura em LoRaWAN; é a
> disciplina básica da tecnologia.

```{=openxml}
<w:p><w:r><w:br w:type="page"/></w:r></w:p>
```

# Parte III — O Sensor Emulado

# 11. Instalando o Simulador

O simulador é escrito em Python e precisa de duas bibliotecas: `pycryptodome`, para
AES-128 e AES-CMAC, e `paho-mqtt`, para a ponte da Parte IV.

**Passo 1.** Abra um terminal no diretório do repositório e crie um ambiente
isolado:

```bash
cd ~/Documents/LoRaWAN-LNS
python3 -m venv .venv
.venv/bin/pip install -r simulator/requirements.txt
```

**Passo 2.** Verifique que a criptografia está correta antes de confiar nela:

```bash
.venv/bin/python simulator/test_lorawan_crypto.py
```

Você deve ver `34 passed, 0 failed`. Quatro desses testes são os vetores oficiais de
AES-CMAC da RFC 4493, de modo que a aprovação prova que o cálculo do MIC segue o
padrão, e não apenas que é internamente consistente.

**Passo 3.** Crie seu arquivo de configuração:

```bash
cp .env.example .env
```

**Passo 4.** Edite o `.env` e preencha os valores das Seções 6 a 9:

```bash
TTN_CLUSTER=eu1                      # o cluster escolhido
TTN_FREQUENCY_PLAN=EU868             # igual ao do gateway e do dispositivo
GATEWAY_EUI=B827EBFFFE000001         # o EUI registrado
DEV_EUI=70B3D57ED0060000             # da página Overview do dispositivo
JOIN_EUI=0000000000000000
APP_KEY=0123456789ABCDEF0123456789ABCDEF
UPLINK_INTERVAL=30
```

O `.env` está listado no `.gitignore`. Nunca o versione: ele contém a AppKey, que é
o segredo raiz do seu dispositivo.

# 12. Executando Seu Primeiro Uplink

Inicie o simulador:

```bash
.venv/bin/python simulator/run_simulation.py --count 3
```

Uma execução bem-sucedida se parece com isto:

```
==========================================================================
  Emulated LoRaWAN sensor -> The Things Network
==========================================================================
  Cluster        : eu1 (eu1.cloud.thethings.network:1700)
  Frequency plan : EU868
  Gateway EUI    : B827EBFFFE000001
  DevEUI         : 70B3D57ED0060000
==========================================================================

[gateway] gateway B827EBFFFE000001 -> eu1.cloud.thethings.network:1700 (UDP)
[device ] join attempt 1/3 (DevNonce=1)
[gateway] uplink   23 bytes  868.3 MHz  SF7BW125  00D3AD1F...
[gateway] downlink  33 bytes  868.3 MHz  SF7BW125
[device ] joined. DevAddr=260BXXXX NetID=000013
[device ]   NwkSKey=...
[device ]   AppSKey=...

[sensor ] {"temperature": 22.31, "humidity": 54.8, "battery": 3650}
[sensor ] -> 08B7370E42 (5 bytes)
[device ] uplink FCnt=0 FPort=1 payload=08B7370E42
[gateway] uplink   18 bytes  868.1 MHz  SF7BW125  40CDAB0B26...
```

Leia com atenção, porque cada linha corresponde a algo estudado na Parte I. O uplink
de 23 bytes é o Join-Request da Seção 4.2. O downlink de 33 bytes é o Join-Accept. O
`DevAddr` é o endereço curto de sessão que a rede alocou. O uplink de 18 bytes são
13 bytes de cabeçalho e MIC mais os seus 5 bytes de medição.

**Opções úteis:**

```bash
SIM=".venv/bin/python simulator/run_simulation.py"

$SIM                 # roda até Ctrl-C
$SIM --count 10      # envia dez uplinks
$SIM --interval 60   # um por minuto
$SIM --confirmed     # pede confirmação
```

O simulador guarda o DevNonce e o contador de quadros em
`simulator/.state-<deveui>.json`, para que parar e reiniciar não produza uma
repetição que a rede rejeitaria. Apague esse arquivo somente se também apagar e
registrar novamente o dispositivo no console.

# 13. Lendo a Aba Live Data

Abra sua aplicação no console e observe a aba **Live data**. Essa visão é a
ferramenta de depuração mais valiosa do LoRaWAN, e aprender a lê-la vale mais do que
qualquer quantidade de tentativa e erro.

Uma primeira execução saudável mostra, nesta ordem:

| Evento | Significado |
| --- | --- |
| **Accept join-request** | O MIC era válido: sua AppKey e seu DevEUI estão corretos |
| **Successfully processed join-request** | Chaves de sessão derivadas, DevAddr alocado |
| **Forward uplink data message** | Chegou um quadro de dados, o MIC conferiu e o payload foi descriptografado |

Clique em qualquer uplink para expandi-lo. Você verá:

* `f_cnt` — o contador de quadros, aumentando de um em um;
* `f_port` — 1, como nosso dispositivo define;
* `frm_payload` — o base64 dos seus cinco bytes;
* `decoded_payload` — temperatura, umidade e bateria, produzidos pelo seu formatter;
* `rx_metadata` — RSSI, SNR e o gateway que ouviu, inventados pelo simulador;
* `consumed_airtime` — quanto tempo a transmissão ocupou a faixa.

Se `decoded_payload` estiver ausente, o payload formatter não foi salvo ou contém
erro. Se nada aparecer, vá à Seção 22.

# 14. Anatomia dos Quadros Que Você Acabou de Enviar

Vale a pena parar para ver exatamente o que o simulador construiu, porque é isso que
um dispositivo real coloca no ar.

**O Join-Request** — 23 bytes:

    00                      MHDR: join-request
    0000000000000000        JoinEUI, com bytes invertidos
    0000 06D0 7ED5 B370     DevEUI, com bytes invertidos
    0100                    DevNonce = 1, little-endian
    A1B2C3D4                MIC: AES-CMAC sobre tudo acima, com a AppKey

**O uplink** — 18 bytes para uma medição de 5 bytes:

    40                      MHDR: dados de subida não confirmados
    CDAB0B26                DevAddr, com bytes invertidos
    80                      FCtrl: ADR habilitado
    0000                    FCnt = 0, little-endian
    01                      FPort = 1
    3F7A19C2E8              FRMPayload: seus 5 bytes, criptografados com a AppSKey
    9E4C1A77                MIC: AES-CMAC sobre o quadro, com a NwkSKey

Três detalhes merecem atenção. Primeiro, o payload está criptografado, de modo que o
dono do gateway e qualquer um escutando o rádio veem apenas texto cifrado. Segundo,
o MIC é calculado sobre um pseudo-cabeçalho que contém o DevAddr e o contador de
quadros *completo* de 32 bits, embora apenas seus 16 bits inferiores sejam
transmitidos — o que vincula cada quadro a um dispositivo em um ponto específico da
sequência. Terceiro, o DevEUI aparece somente no join; uplinks comuns usam o DevAddr
curto, de modo que um ouvinte passivo não consegue rastrear trivialmente um
dispositivo entre sessões.

A implementação está em `simulator/lorawan_crypto.py`, escrita para ser lida: cada
função corresponde a uma seção numerada da especificação LoRaWAN.

```{=openxml}
<w:p><w:r><w:br w:type="page"/></w:r></w:p>
```

# Parte IV — AWS IoT Core

# 15. Como a TTN e o AWS IoT Core São Conectados

Suas medições já estão na The Things Network. Levá-las ao AWS IoT Core exige
entender um obstáculo.

O AWS IoT Core aceita dois tipos de cliente: clientes MQTT que apresentam um
**certificado cliente X.509** e clientes HTTP que assinam cada requisição com
credenciais **AWS SigV4**. Um webhook da TTN não faz nem um nem outro — ele envia um
POST HTTPS simples com cabeçalhos estáticos opcionais. Portanto os dois sistemas não
podem ser ligados diretamente.

Algo precisa ficar entre eles e traduzir. As opções são:

| Abordagem | Como funciona | Veredito |
| --- | --- | --- |
| **Ponte MQTT** (usada aqui) | Um pequeno programa assina o broker MQTT da TTN e republica no AWS IoT Core usando o certificado | Mais simples de entender, sem custo AWS, roda em qualquer lugar |
| Webhook → API Gateway → Lambda | A TTN posta no API Gateway; uma Lambda publica no IoT Core | Serverless, mas três serviços a mais para configurar e depurar |
| AWS IoT Core for LoRaWAN | A AWS executa o próprio servidor de rede; os gateways se conectam diretamente à AWS | Arquitetura totalmente diferente — substitui a TTN em vez de integrá-la |

Usaremos a ponte. São 300 linhas de Python legível, não custa nada e torna o fluxo
de dados visível enquanto você aprende. A mesma lógica depois se muda para um
contêiner ou uma Lambda sem mudar de forma.

A ponte mantém duas conexões MQTT abertas ao mesmo tempo:

    Broker TTN                          AWS IoT Core
    eu1.cloud.thethings.network:8883    a13bm01k8tg2b8-ats.iot.us-east-1.amazonaws.com:8883
    TLS + usuário/chave de API          TLS mútuo + certificado cliente X.509
              \                                    /
               \                                  /
                +--- bridge/ttn_to_awsiot.py ----+
                      assina v3/.../up
                      remodela o JSON
                      publica lorawan/<device>/uplink

# 16. Preparando o AWS IoT Core

Você precisa de três coisas na AWS: uma **Thing** (o registro do dispositivo na
nuvem), um **certificado** (sua identidade) e uma **policy** (o que essa identidade
pode fazer). Este tutorial supõe que os dois primeiros já existem — os certificados
no diretório `certificates/` deste repositório pertencem a uma Thing chamada
**Kurc-Building-Central** — e se concentra no terceiro, porque é na policy que
nasce quase todo problema de AWS IoT.

## 16.1 Descubra seu endpoint

Cada conta AWS tem seu próprio endpoint IoT. No console ele fica em **Settings**;
pela linha de comando:

```bash
aws iot describe-endpoint --endpoint-type iot:Data-ATS --region us-east-1
```

O endpoint usado ao longo deste tutorial é:

    a13bm01k8tg2b8-ats.iot.us-east-1.amazonaws.com

O sufixo `-ats` importa: significa que o endpoint apresenta um certificado
encadeado à raiz Amazon Trust Services, que é o arquivo `AmazonRootCA1.pem` do
diretório `certificates/`. Um endpoint antigo, sem `-ats`, exigiria outro
certificado raiz.

## 16.2 Os quatro arquivos

| Arquivo | Função |
| --- | --- |
| `AmazonRootCA1.pem` | Certificado raiz da Amazon. Seu cliente o usa para verificar que realmente está falando com a AWS |
| `Kurc-Building-Central-certificate.pem.crt` | Seu certificado cliente. A AWS o usa para identificá-lo |
| `Kurc-Building-Central-private.pem.key` | A chave privada correspondente. **É um segredo.** Quem a tiver pode agir como esta Thing |
| `Kurc-Building-Central-public.pem.key` | A chave pública. A ponte não precisa dela; guarde para referência |

O diretório `certificates/` está listado no `.gitignore`. Chaves privadas jamais
devem ser versionadas, e a AWS não reemite uma chave privada — se vazar, o único
remédio é revogar o certificado e criar outro.

## 16.3 A policy — o passo que pega todo mundo

Uma policy do AWS IoT é anexada ao *certificado* e lista as operações MQTT
permitidas. São quatro, e são independentes:

| Ação | Concede | Formato do recurso |
| --- | --- | --- |
| `iot:Connect` | Abrir conexão com determinado client ID | `client/<client-id>` |
| `iot:Publish` | Enviar em um tópico | `topic/<tópico>` |
| `iot:Subscribe` | Solicitar assinatura | `topicfilter/<filtro>` |
| `iot:Receive` | De fato receber num tópico assinado | `topic/<tópico>` |

Anexe a policy a seguir ao seu certificado, substituindo `ACCOUNT_ID` pelo número de
12 dígitos da sua conta AWS e ajustando a região se necessário. Ela também está
salva em `bridge/aws-iot-policy.json`.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "iot:Connect",
      "Resource": "arn:aws:iot:us-east-1:ACCOUNT_ID:client/Kurc-Building-Central"
    },
    {
      "Effect": "Allow",
      "Action": "iot:Publish",
      "Resource": "arn:aws:iot:us-east-1:ACCOUNT_ID:topic/lorawan/*"
    },
    {
      "Effect": "Allow",
      "Action": "iot:Subscribe",
      "Resource": "arn:aws:iot:us-east-1:ACCOUNT_ID:topicfilter/lorawan/*"
    },
    {
      "Effect": "Allow",
      "Action": "iot:Receive",
      "Resource": "arn:aws:iot:us-east-1:ACCOUNT_ID:topic/lorawan/*"
    }
  ]
}
```

Para anexá-la pelo console: **AWS IoT Core → Security → Policies → Create policy**,
cole o JSON e depois **Security → Certificates → seu certificado → Actions → Attach
policy**.

> **Leia isto antes de depurar qualquer coisa.** Quando uma policy permite
> `iot:Connect` mas não `iot:Publish`, o AWS IoT não retorna erro. Ele aceita a
> conexão, descarta silenciosamente a publicação e fecha o socket. A biblioteca
> cliente relata apenas uma desconexão genérica e então reconecta, produzindo um
> laço infinito de conexão e desconexão que parece exatamente uma falha de rede. Os
> certificados fornecidos com este repositório foram verificados contra o endpoint
> acima e se comportam precisamente assim: a conexão é aceita e mantida
> indefinidamente, e qualquer publicação provoca desconexão imediata. **Anexar uma
> policy com `iot:Publish` é um passo obrigatório, não opcional.**

## 16.4 Verifique o lado AWS isoladamente

Antes de envolver a TTN, prove que o trecho AWS funciona:

```bash
.venv/bin/python bridge/ttn_to_awsiot.py --self-test
```

Isso conecta com o certificado e publica uma mensagem sintética em
`lorawan/simulated-sensor-selftest/uplink`. Em outra janela, abra o console AWS:
**AWS IoT Core → Test → MQTT test client**, assine `lorawan/#` e execute o comando
de novo. A mensagem deve aparecer, e o programa deve terminar com:

```
[test   ] OK — 1 message published, connection still open.
```

Se faltar `iot:Publish` na policy, o autoteste detecta a desconexão reveladora e
avisa explicitamente, encerrando com status 1:

```
[test   ] FAILED — AWS closed the connection immediately after the publish.
[test   ]   This is how AWS IoT reports an unauthorised publish: no error,
[test   ]   just a disconnection. The policy attached to the certificate
[test   ]   must allow iot:Publish on 'topic/lorawan/*'.
```

Nesse caso, volte à Seção 16.3.

# 17. Criando a Chave de API MQTT da TTN

**Passo 1.** No console da TTN, abra sua aplicação, depois **Integrations** e então
**MQTT**.

**Passo 2.** Anote o **Public address** (`eu1.cloud.thethings.network`) e o
**Username**, que tem a forma `<application-id>@ttn`. O sufixo `@ttn` é o nome do
tenant da Community Edition; no The Things Stack Cloud seria o ID do seu próprio
tenant.

**Passo 3.** Clique em **Generate new API key**. **Copie-a imediatamente** — ela é
exibida uma única vez e não pode ser recuperada depois. A chave começa com `NNSXS.`.

**Passo 4.** Acrescente os dois valores ao `.env`:

```bash
TTN_APP_ID=lorawan-aws-tutorial
TTN_API_KEY=NNSXS.XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX
TTN_TENANT=ttn

AWS_IOT_ENDPOINT=a13bm01k8tg2b8-ats.iot.us-east-1.amazonaws.com
AWS_IOT_CLIENT_ID=Kurc-Building-Central
AWS_IOT_TOPIC_PREFIX=lorawan
CERT_DIR=certificates
AWS_IOT_CERT_FILE=Kurc-Building-Central-certificate.pem.crt
AWS_IOT_KEY_FILE=Kurc-Building-Central-private.pem.key
```

# 18. Executando a Ponte

Agora você precisa de dois terminais: um para o sensor, outro para a ponte.

**Terminal 1 — a ponte:**

```bash
.venv/bin/python bridge/ttn_to_awsiot.py
```

```
17:42:10 [aws    ] connecting to a13bm01k8tg2b8-ats.iot....:8883 (mutual TLS)
17:42:10 [aws    ] connected as 'Kurc-Building-Central'
17:42:11 [ttn    ] connected as 'lorawan-aws-tutorial@ttn'
17:42:11 [ttn    ] subscribed <- v3/lorawan-aws-tutorial@ttn/devices/+/up
17:42:11 [bridge ] running — press Ctrl-C to stop
```

**Terminal 2 — o sensor:**

```bash
.venv/bin/python simulator/run_simulation.py --interval 30
```

Em menos de um segundo após cada uplink, a ponte informa:

```
17:42:45 [ttn    ] uplink from simulated-sensor-01  FCnt=0  RSSI=-97
                   temperature=22.31, humidity=54.8, battery=3650
17:42:45 [aws    ] published -> lorawan/simulated-sensor-01/uplink
```

Essa linha é o tutorial inteiro num só lugar: uma medição inventada por um objeto
Python, embrulhada num quadro LoRaWAN genuíno, roteada por um servidor de rede real
em outro continente e entregue dentro da sua própria conta AWS.

**Opções úteis:**

```bash
BRIDGE=".venv/bin/python bridge/ttn_to_awsiot.py"

$BRIDGE --dry-run     # imprime o JSON, não publica
$BRIDGE --self-test   # testa só o trecho AWS
$BRIDGE --downlinks   # também repassa comandos à TTN
```

# 19. Verificando os Dados no AWS IoT Core

Abra **AWS IoT Core → Test → MQTT test client** e assine `lorawan/#`. Cada uplink
chega como um documento JSON plano:

```json
{
  "device_id": "simulated-sensor-01",
  "application_id": "lorawan-aws-tutorial",
  "dev_eui": "70B3D57ED0060000",
  "dev_addr": "260BXXXX",
  "received_at": "2026-08-03T17:42:45.123456789Z",
  "f_port": 1,
  "f_cnt": 0,
  "frm_payload_b64": "CLc3DkI=",
  "rssi": -97,
  "snr": 7.2,
  "gateway_id": "virtual-gateway",
  "spreading_factor": 7,
  "bandwidth": 125000,
  "consumed_airtime": "0.056576s",
  "temperature": 22.31,
  "humidity": 54.8,
  "battery": 3650,
  "decoded_payload": { "temperature": 22.31, "humidity": 54.8, "battery": 3650 }
}
```

As medições decodificadas aparecem duas vezes: aninhadas em `decoded_payload`, como
a TTN as envia, e achatadas no nível superior. O achatamento é feito pela função
`transform` da ponte, e existe para tornar legível o SQL das regras do AWS IoT —
você pode escrever `SELECT temperature FROM ...` em vez de navegar por três níveis
de aninhamento.

# 20. Fazendo Algo Com os Dados

Dados parados num tópico MQTT ainda não são úteis. As **Regras do AWS IoT** assinam
um filtro de tópico, executam uma instrução SQL sobre cada mensagem e encaminham o
resultado a outro serviço da AWS.

Crie uma em **AWS IoT Core → Message routing → Rules → Create rule**.

**Exemplo 1 — armazenar cada leitura no DynamoDB.**

```sql
SELECT device_id, f_cnt, temperature, humidity, battery, rssi, snr,
       timestamp() AS ts
FROM 'lorawan/+/uplink'
```

Ação: *DynamoDB v2*, com `device_id` como chave de partição e `ts` como chave de
ordenação.

**Exemplo 2 — alertar quando uma sala esquentar demais.**

```sql
SELECT device_id, temperature, timestamp() AS ts
FROM 'lorawan/+/uplink'
WHERE temperature > 30
```

Ação: *SNS*, publicando num tópico com seu e-mail inscrito.

**Exemplo 3 — sinalizar dispositivos com bateria acabando.**

```sql
SELECT device_id, battery
FROM 'lorawan/+/uplink'
WHERE battery < 3200
```

**Exemplo 4 — uma série temporal para painéis.** Envie a mesma seleção ao *Amazon
Timestream* e visualize com o Amazon Managed Grafana ou uma instância local do
Grafana.

Sobre custos: o nível gratuito do AWS IoT Core cobre muito mais mensagens do que
este tutorial gera, e um dispositivo enviando a cada trinta segundos produz cerca de
2.880 mensagens por dia. Os serviços de destino — DynamoDB, Timestream, SNS — têm
preços próprios, então crie-os deliberadamente e apague-os quando terminar os
experimentos.

```{=openxml}
<w:p><w:r><w:br w:type="page"/></w:r></w:p>
```

# Parte V — Indo Além

# 21. Downlinks: Enviando Comandos de Volta ao Dispositivo

Um downlink percorre o caminho inverso: AWS → ponte → TTN → gateway → dispositivo.
Lembre-se da Seção 2.5: um dispositivo Classe A só escuta nas duas janelas curtas
que se seguem ao seu próprio uplink, de modo que um downlink enfileirado agora é
entregue depois da próxima transmissão do dispositivo — até `UPLINK_INTERVAL`
segundos mais tarde.

**Passo 1.** Inicie a ponte com o repasse de downlinks habilitado:

```bash
.venv/bin/python bridge/ttn_to_awsiot.py --downlinks
```

Ela assina `lorawan/+/downlink` no AWS IoT Core.

**Passo 2.** No MQTT test client da AWS, publique em
`lorawan/simulated-sensor-01/downlink`:

```json
{ "payload_hex": "003C", "f_port": 2 }
```

**Passo 3.** A ponte converte o hexadecimal em base64 e publica no tópico
`down/push` da TTN. A TTN o enfileira. No próximo uplink do dispositivo, o servidor
de rede agenda a transmissão e o simulador imprime:

```
[device ] downlink FPort=2 payload=003C MIC=ok
```

`003C` é 60 em dois bytes — pela convenção de `payload_formatter.js`, uma instrução
para mudar o intervalo de envio para sessenta segundos. Um dispositivo real
interpretaria esses bytes e mudaria de comportamento; estender o
`virtual_device.py` para agir sobre eles é um excelente exercício.

Downlinks são escassos. O gateway obedece aos mesmos limites de ciclo de trabalho do
dispositivo, e cada downlink impede o gateway de receber enquanto transmite. Envie
mudanças de configuração, não um fluxo de comandos.

# 22. Solução de Problemas

## 22.1 Nada aparece no console da TTN

| Verificação | Como |
| --- | --- |
| O gateway está registrado? | Console → Gateways. O EUI deve ser idêntico a `GATEWAY_EUI` |
| A porta UDP 1700 de saída está liberada? | Redes corporativas e universitárias costumam bloqueá-la. Teste com roteamento pelo celular |
| O cluster está correto? | Um gateway registrado em `eu1` nunca verá tráfego enviado a `nam1` |
| O gateway está "connected"? | A aba Live data do gateway deve mostrar mensagens de status a cada 30 segundos |

## 22.2 O join nunca é concluído

Esta é a falha mais comum, e tem quatro causas.

| Sintoma | Causa | Correção |
| --- | --- | --- |
| Nenhum join-request no console | O tráfego não chega à TTN | Veja 22.1 |
| "Join-request received" e nada depois | O DevEUI não está registrado nesta aplicação | Confira o DevEUI, caractere por caractere |
| Erro de MIC no join-request | A AppKey não confere | Copie a AppKey novamente do console |
| "DevNonce has already been used" | O arquivo de estado do simulador foi apagado, ou o dispositivo foi registrado de novo | Apague `simulator/.state-*.json` **e** zere os join nonces no console (End device → General settings → Join settings → Resets join nonces) |
| Join-request aceito, mas nenhum Join-Accept chega | O gateway não está registrado, então a rede não tem para onde enviar o downlink | Registre o gateway (Seção 7) |

## 22.3 Uplinks chegam, mas `decoded_payload` está ausente

O payload formatter não foi salvo, está na aplicação errada ou lança erro. Abra
**Payload formatters → Uplink**, use o painel **Test** com `09 1E 37 0E 42` e leia o
vetor `errors`.

## 22.4 A ponte conecta na AWS e desconecta em seguida

A policy do IoT não tem `iot:Publish`, ou o tópico da policy não corresponde ao
tópico usado. Veja a Seção 16.3. Isso não gera mensagem de erro da AWS — apenas a
desconexão —, então é fácil confundir com problema de rede.

## 22.5 A ponte não conecta na AWS de jeito nenhum

| Mensagem | Causa |
| --- | --- |
| `certificate verify failed` | CA raiz errada. Use `AmazonRootCA1.pem` com endpoint `-ats` |
| `Connection refused` / timeout | Endpoint ou região errados, ou porta 8883 bloqueada |
| Conecta e cai sem publicar nada | Outro cliente está usando o mesmo client ID. A AWS permite uma conexão por client ID e desconecta a mais antiga |

## 22.6 A ponte conecta, mas nenhum uplink chega da TTN

Verifique os direitos da chave de API: ela precisa de **read application traffic**.
Confirme que `TTN_APP_ID` é idêntico ao do console e que `TTN_TENANT` é `ttn` na
Community Edition. Confirme que o simulador está de fato rodando e que seus uplinks
aparecem no Live data do console.

## 22.7 Uplinks são rejeitados após um reinício

O contador de quadros retrocedeu. O simulador o guarda em
`simulator/.state-<deveui>.json`; se esse arquivo se perder, refaça o join apagando-o
e deixando o dispositivo executar um join novo, o que zera o contador de forma
legítima.

# 23. Uso Justo e Segurança

## 23.1 Política de uso justo da The Things Network

A Community Edition é gratuita porque todos mantêm o uso moderado. A orientação
publicada é:

* em média **30 segundos de tempo de ar de uplink por dispositivo por dia** — cerca
  de 20 a 30 mensagens diárias em SF12, ou várias centenas em SF7;
* no máximo **10 mensagens de downlink por dispositivo por dia**, incluindo
  confirmações;
* gateways devem ficar abertos a todo o tráfego da comunidade.

Nosso padrão de um uplink a cada trinta segundos em SF7 consome cerca de 160
segundos de tempo de ar por dia, o que excede a orientação. Isso é aceitável para
uma sessão curta de aprendizado, mas **não deixe o simulador rodando por dias**. Use
`--count` durante os experimentos e eleve `UPLINK_INTERVAL` para 300 segundos ou
mais em qualquer execução prolongada. Isso importa: a rede comunitária é um recurso
compartilhado, custeado pelos gateways de outras pessoas.

## 23.2 Protegendo suas chaves

| Segredo | Onde fica | Se vazar |
| --- | --- | --- |
| **AppKey** | `.env`, console TTN | Qualquer um pode se passar pelo seu dispositivo. Gere outra e refaça o join |
| **Chave de API da TTN** | `.env` | Qualquer um pode ler seus dados e enfileirar downlinks. Revogue-a no console |
| **Chave privada AWS** | `certificates/` | Qualquer um pode agir como sua Thing. Desative o certificado na AWS e emita outro |

Tanto `.env` quanto `certificates/` estão no `.gitignore`. Verifique com:

```bash
git check-ignore -v .env certificates/
git status --short
```

Nenhum dos dois deve aparecer na saída de `git status`. Se um segredo já foi
versionado alguma vez, removê-lo num commit posterior não basta — ele permanece no
histórico e precisa ser rotacionado.

## 23.3 O que o LoRaWAN protege, e o que não protege

Os payloads são criptografados ponta a ponta, do dispositivo ao Servidor de
Aplicação, de modo que operadores de gateway não conseguem lê-los. Os quadros são
assinados, então não podem ser forjados nem modificados. Os contadores de quadro
bloqueiam repetições.

Mas os metadados não são secretos. Um ouvinte passivo enxerga o DevAddr, o contador
de quadros, o tamanho do payload e o instante da transmissão. Análise de tráfego
sobre um dispositivo que só transmite quando uma porta se abre continua revelando
quando a porta se abriu. Criptografe o significado, não apenas os bytes, quando isso
importar.

# 24. Referência de Comandos

```bash
# Preparação, uma única vez
python3 -m venv .venv
.venv/bin/pip install -r simulator/requirements.txt
cp .env.example .env                       # depois edite o .env

# Verificar a criptografia LoRaWAN (offline, sem conta)
.venv/bin/python simulator/test_lorawan_crypto.py

# Verificar apenas o trecho AWS
.venv/bin/python bridge/ttn_to_awsiot.py --self-test

# Operação normal, dois terminais
.venv/bin/python bridge/ttn_to_awsiot.py
.venv/bin/python simulator/run_simulation.py --interval 60

# Observar a TTN diretamente, sem a AWS
mosquitto_sub -h eu1.cloud.thethings.network -p 8883 --capath /etc/ssl/certs/ \
  -u "lorawan-aws-tutorial@ttn" -P "NNSXS.SUA_CHAVE" \
  -t "v3/+/devices/+/up" -v

# Confirmar que nenhum segredo está versionado
git check-ignore -v .env certificates/
```

**Estrutura do repositório**

| Caminho | Finalidade |
| --- | --- |
| `simulator/lorawan_crypto.py` | AES-CMAC, criptografia e derivação de chaves LoRaWAN 1.0.x |
| `simulator/virtual_gateway.py` | Protocolo Semtech UDP packet forwarder |
| `simulator/virtual_device.py` | Join OTAA, uplinks e o sensor simulado |
| `simulator/run_simulation.py` | O programa que você executa |
| `simulator/test_lorawan_crypto.py` | 34 autotestes, incluindo vetores da RFC 4493 |
| `simulator/payload_formatter.js` | Para colar no console da TTN |
| `bridge/ttn_to_awsiot.py` | MQTT da TTN → AWS IoT Core |
| `bridge/aws-iot-policy.json` | A policy IoT de que o certificado precisa |
| `.env.example` | Modelo de configuração |

# 25. Glossário

**ABP** — Activation By Personalisation. As chaves de sessão são gravadas no
dispositivo em vez de negociadas. Mais simples e mais fraco que o OTAA.

**ADR** — Adaptive Data Rate. A rede instrui o dispositivo a usar o spreading factor
mais rápido que ainda funcione de forma confiável.

**AppKey** — O segredo raiz de 16 bytes de um dispositivo OTAA. Todas as chaves de
sessão derivam dele.

**AppSKey** — Application Session Key. Criptografa o payload entre o dispositivo e o
Servidor de Aplicação.

**Ciclo de trabalho (duty cycle)** — Limite legal de quanto tempo um transmissor
pode ocupar uma faixa.

**Classe A / B / C** — Com que frequência um dispositivo escuta downlinks. Veja a
Seção 2.5.

**DevAddr** — Endereço curto de 4 bytes atribuído durante o join e usado em todos os
quadros seguintes.

**DevEUI** — Número de série permanente de 8 bytes do dispositivo.

**DevNonce** — Contador incluído em cada Join-Request, que a rede memoriza para
bloquear repetições.

**Downlink** — Mensagem da rede para o dispositivo.

**FCnt** — Contador de quadros. Aumenta a cada uplink; a rede rejeita repetições.

**FPort** — Número de porta de aplicação, de 1 a 223, que distingue tipos de
mensagem. A porta 0 transporta comandos MAC.

**FRMPayload** — O payload de aplicação criptografado dentro de um quadro.

**Gateway** — Receptor que encaminha quadros LoRa ao servidor de rede. Não consegue
descriptografar payloads.

**JoinEUI (AppEUI)** — Identificador de 8 bytes do join server. Geralmente tudo zero
na TTN.

**LNS** — LoRaWAN Network Server. Cuida de MICs, deduplicação, ADR e agendamento.

**LoRa** — A modulação de rádio. **LoRaWAN** — O protocolo acima dela.

**MIC** — Message Integrity Code. Quatro bytes de AES-CMAC que provam a
autenticidade de um quadro.

**OTAA** — Over-The-Air Activation. O dispositivo faz join e recebe chaves de sessão
novas. Recomendado.

**Payload formatter** — JavaScript executado no Servidor de Aplicação que converte
bytes brutos em campos nomeados.

**RSSI / SNR** — Intensidade do sinal recebido e relação sinal-ruído. O LoRa
decodifica com sucesso mesmo com SNR negativa.

**Semtech UDP packet forwarder** — Protocolo original, sem autenticação, entre
gateway e servidor de rede, na porta UDP 1700.

**Spreading factor (SF7–SF12)** — Troca taxa de dados por alcance. Veja a Seção 2.3.

**Thing** — No AWS IoT Core, o registro do dispositivo na nuvem, ao qual se anexam
certificados e policies.

**TLS mútuo (mTLS)** — Ambos os lados apresentam certificados. O AWS IoT Core exige
isso para MQTT.

**Uplink** — Mensagem do dispositivo para a rede.

# 26. Referências

1. The Things Network. *Console da Community Edition*.
   <https://console.cloud.thethings.network>
2. The Things Network. *Cadastro de conta (The Things ID)*.
   <https://account.thethingsnetwork.org/>
3. The Things Network. *Documentação LoRaWAN para iniciantes*.
   <https://www.thethingsnetwork.org/docs/lorawan/>
4. The Things Network. *Política de Uso Justo*.
   <https://www.thethingsnetwork.org/docs/lorawan/duty-cycle/>
5. The Things Industries. *Cadastro de gateways*.
   <https://www.thethingsindustries.com/docs/gateways/>
6. The Things Industries. *Cadastro de dispositivos*.
   <https://www.thethingsindustries.com/docs/devices/>
7. The Things Industries. *Payload formatters*.
   <https://www.thethingsindustries.com/docs/integrations/payload-formatters/>
8. The Things Industries. *Servidor MQTT, tópicos e chaves de API*.
   <https://www.thethingsindustries.com/docs/integrations/mqtt/>
9. The Things Network. *Repositório de código lorawan-stack*.
   <https://github.com/TheThingsNetwork/lorawan-stack>
10. LoRa Alliance. *Especificação LoRaWAN 1.0.3*.
    <https://lora-alliance.org/resource_hub/lorawan-specification-v1-0-3/>
11. LoRa Alliance. *RP002 Regional Parameters*.
    <https://lora-alliance.org/resource_hub/rp2-1-0-3-lorawan-regional-parameters/>
12. Semtech. *Visão geral técnica de LoRa e LoRaWAN*.
    <https://lora-developers.semtech.com/documentation/tech-papers-and-guides/lora-and-lorawan/>
13. Semtech. *packet_forwarder — especificação do protocolo UDP*.
    <https://github.com/Lora-net/packet_forwarder/blob/master/PROTOCOL.TXT>
14. IETF. *RFC 4493 — The AES-CMAC Algorithm*.
    <https://www.rfc-editor.org/rfc/rfc4493>
15. Amazon Web Services. *Guia do desenvolvedor do AWS IoT Core*.
    <https://docs.aws.amazon.com/iot/latest/developerguide/what-is-aws-iot.html>
16. Amazon Web Services. *Ações e recursos de policies do AWS IoT Core*.
    <https://docs.aws.amazon.com/iot/latest/developerguide/iot-policy-actions.html>
17. Amazon Web Services. *Certificados de dispositivo e autenticação mútua*.
    <https://docs.aws.amazon.com/iot/latest/developerguide/device-certs-your-own.html>
18. Amazon Web Services. *Regras do AWS IoT e referência SQL*.
    <https://docs.aws.amazon.com/iot/latest/developerguide/iot-rules.html>
19. Amazon Web Services. *Endpoints do AWS IoT Core*.
    <https://docs.aws.amazon.com/iot/latest/developerguide/iot-connect-devices.html>
20. Eclipse Foundation. *Cliente MQTT Paho para Python*.
    <https://eclipse.dev/paho/index.php?page=clients/python/index.php>
21. PyCryptodome. *Biblioteca de criptografia para Python*.
    <https://pycryptodome.readthedocs.io/>
22. The Things Network. *Mapa de cobertura de gateways*.
    <https://www.thethingsnetwork.org/map>
23. ChirpStack. *Servidor de rede LoRaWAN alternativo, de código aberto*.
    <https://www.chirpstack.io/>
24. Anatel. *Requisitos técnicos para equipamentos de radiação restrita (faixa 902–928 MHz)*.
    <https://www.gov.br/anatel/pt-br>
25. Pandoc. *Conversor de documentos usado para gerar este tutorial*.
    <https://pandoc.org/>

---

*Versão 2 (V2). Repositório complementar: `simulator/`, `bridge/` e `.env.example`
contêm todos os programas citados acima.*
