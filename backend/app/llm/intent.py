import json
import logging

from app.live.musical_curado import permitidos_para_classificar
from app.llm.client import gerar_classificacao
from app.models.programa import Programa
from app.models.radio_config import RadioConfig

logger = logging.getLogger("radialista.intent")

ACOES_VALIDAS = {"abraco", "musica", "sorteio", "guardar"}

NATUREZAS_VALIDAS = {
    "recado_comum",
    "participacao_sorteio",
    "reacao_engracada",
    "pedido_musica",
    "reclamacao",
    "pergunta",
    "outro",
}


def classificar_intencao(
    config: RadioConfig, programa: Programa, texto_usuario: str
) -> tuple[str, str | None, str]:
    """Classifica a mensagem do ouvinte pra uma acao de bastidor -- a resposta privada é tratada separadamente.

    Retorna (acao, musica_query, natureza):
    - "musica": ouvinte PEDIU explicitamente uma musica/artista/dedicatoria -> entra na fila pra tocar ao vivo.
    - "abraco": ouvinte PEDIU explicitamente pra ser mencionado/saudado no ar -> entra na fila pro "alo".
    - "sorteio": ouvinte PEDIU explicitamente pra participar/confirmar participacao num sorteio ou
      promocao da radio -> entra na fila pra confirmacao no ar. A confirmacao em si e' sempre
      deterministica (quem pede, participa -- ver Frente S), o LLM so' classifica a intencao aqui,
      nunca decide elegibilidade.
    - "guardar": qualquer outra coisa (recado sem pedido, elogio, desabafo, spam, fora de escopo,
      ou pedido de musica fora do estilo permitido pelo programa) -- nunca vai ao ar so' por
      "merecer"; sem pedido explicito (ou fora do estilo aceito), so' fica registrado no log.

    natureza classifica o QUE a mensagem e' (independente da acao), pra calibrar como o locutor
    reage quando ela for lida ao vivo: "recado_comum", "participacao_sorteio", "reacao_engracada",
    "pedido_musica", "reclamacao", "pergunta" ou "outro". Falha ou resposta invalida cai no
    fallback "outro" (nao bloqueia nada, so' afeta o tom da reacao).
    """
    estilos_permitidos = list(
        dict.fromkeys([*(programa.generos_musicais or []), *permitidos_para_classificar(programa)])
    )

    system_prompt_linhas = [
        f"Voce e o assistente de bastidores de {config.nome_locutor}, uma radio.",
        "Um ouvinte mandou mensagem no WhatsApp da radio. A resposta privada é tratada por outro componente.",
        "Sua unica tarefa: classificar a mensagem numa acao de bastidor pro locutor usar ao vivo.",
        "Regra geral: SO' vai ao ar (musica ou abraco) se o ouvinte PEDIU EXPLICITAMENTE isso. "
        "Elogio, recado, desabafo ou saudacao SEM pedido claro de tocar musica ou de ser "
        "mencionado no ar NAO conta como pedido -- classifique como guardar, mesmo que pareca "
        "algo bonito de ler ao vivo. Na duvida entre um pedido implicito e nenhum pedido, "
        "escolha guardar.",
        '- "musica": pede explicitamente uma musica, artista ou dedicatoria musical especifica.',
        '- "abraco": pede explicitamente pra ser mencionado, saudado ou mandar um "alo" ao vivo '
        "(locutor vai falar o nome dele e comentar o que ele mandou).",
        '- "sorteio": pede explicitamente pra participar ou confirmar participacao num sorteio '
        "ou promocao da radio.",
        '- "guardar": qualquer coisa sem pedido explicito de musica, de aparecer no ar ou de '
        "participar de sorteio -- inclui elogio, desabafo, saudacao simples, spam ou fora do "
        "escopo da radio.",
        "Leve em conta o CONTEXTO completo da mensagem antes de decidir, nao so' uma palavra "
        "isolada. Mensagem confusa, incompleta, cortada no meio, cheia de erro de "
        "autocorretor/digitacao, so' com simbolos/letras soltas, ou que parece ter sido "
        "enviada sem querer (toque acidental, mensagem de teste, texto sem sentido) NAO deve "
        "ir ao ar mesmo se contiver uma palavra-chave como \"musica\" ou \"alo\" -- so' "
        "classifique como musica/abraco se o pedido for claro e coerente; na duvida sobre se "
        "a mensagem faz sentido, escolha guardar.",
    ]

    if estilos_permitidos:
        system_prompt_linhas.append(
            "Este programa SO' toca musica dentro destes estilos/musicas permitidas: "
            + ", ".join(estilos_permitidos)
            + ". Se o pedido for de uma musica, artista ou estilo que NAO se encaixa em nenhum "
            "desses permitidos, classifique como \"guardar\" em vez de \"musica\", mesmo sendo "
            "um pedido explicito."
        )

    system_prompt_linhas.append(
        "Alem da acao, classifique tambem a NATUREZA da mensagem -- o que ela e', pra calibrar "
        "como o locutor vai reagir ao ler ela ao vivo (isso e' independente da acao acima):"
    )
    system_prompt_linhas.append('- "recado_comum": recado, elogio ou saudacao sem categoria mais especifica.')
    system_prompt_linhas.append('- "participacao_sorteio": pedido de participar de sorteio ou promocao.')
    system_prompt_linhas.append('- "reacao_engracada": mensagem bem-humorada, piada, brincadeira.')
    system_prompt_linhas.append('- "pedido_musica": pedido de musica, artista ou dedicatoria musical.')
    system_prompt_linhas.append('- "reclamacao": critica, reclamacao ou desabafo negativo.')
    system_prompt_linhas.append('- "pergunta": pergunta direta esperando resposta do locutor.')
    system_prompt_linhas.append('- "outro": nao se encaixa em nenhuma das anteriores.')
    system_prompt_linhas.append("Responda APENAS com um JSON compacto, sem markdown e sem explicacao:")
    system_prompt_linhas.append(
        '{"acao": "musica|abraco|sorteio|guardar", "musica_query": "artista/musica pedida ou null", '
        '"natureza": "recado_comum|participacao_sorteio|reacao_engracada|pedido_musica|reclamacao|'
        'pergunta|outro"}'
    )
    system_prompt = "\n".join(system_prompt_linhas)

    try:
        texto_resposta = gerar_classificacao(system_prompt, texto_usuario)
    except Exception:
        logger.exception("Falha ao classificar intencao, usando fallback 'guardar'")
        return "guardar", None, "outro"

    try:
        dados = json.loads(texto_resposta)
        acao = dados.get("acao")
        if acao not in ACOES_VALIDAS:
            raise ValueError(f"acao invalida: {acao!r}")
        musica_query = dados.get("musica_query")
        natureza = dados.get("natureza")
        if natureza not in NATUREZAS_VALIDAS:
            natureza = "outro"
        return acao, (str(musica_query) if musica_query else None), natureza
    except (json.JSONDecodeError, AttributeError, ValueError):
        logger.warning("Resposta de classificacao invalida: %r", texto_resposta)
        return "guardar", None, "outro"
