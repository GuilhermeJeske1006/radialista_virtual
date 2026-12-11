"""Direção e repertório curado do formato musical com curadoria (usado também pelo flashback 1970–1999).

Sem rede nem efeitos colaterais. O formato vale para qualquer programa musical: o repertório vem de
`programa.musicas_permitidas`; só o perfil legado `flashback` cai na reserva de clássicos 1970–1999 quando a lista está vazia.
"""
import re

from app.live import bordoes, reserva_ampliada
from app.live.identidade_musical import normalizar

ID = "musical_curado"
PERFIL_LEGADO_FLASHBACK = "flashback"
INTERVALO_ARTISTA_MIN = 45
ROTEIRO = (
    "abertura", "musica", "musica", "comentario", "musica", "musica", "identificacao",
    "musica", "musica", "chamada_ouvinte", "musica", "musica", "vinheta",
)
# Obras de reserva, não IDs de vídeo: toda resolução ainda precisa validar artista,
# título, versão e disponibilidade. A seleção não usa o ano de upload como ano da obra.
RESERVA = (
    ("Cyndi Lauper", "Girls Just Want to Have Fun"),
    ("Michael Jackson", "Billie Jean"),
    ("Madonna", "Like a Prayer"),
    ("a-ha", "Take on Me"),
    ("Tears For Fears", "Everybody Wants To Rule The World"),
    ("Eurythmics", "Sweet Dreams (Are Made of This)"),
    ("Queen", "Another One Bites the Dust"),
    ("Billy Joel", "Uptown Girl"),
    ("Annie Lennox", "Walking on Broken Glass"),
    ("Cher", "Believe"),
    ("Tim Maia", "Não Quero Dinheiro (Só Quero Amar)"),
    ("Jorge Ben Jor", "Taj Mahal"),
    ("Lulu Santos", "Tempos Modernos"),
    ("Legião Urbana", "Tempo Perdido"),
    ("Earth, Wind & Fire", "September"),
    ("Kool & The Gang", "Celebration"),
    ("Bee Gees", "Stayin' Alive"),
    ("ABBA", "Dancing Queen"),
    ("Rick Astley", "Never Gonna Give You Up"),
    ("Depeche Mode", "Enjoy the Silence"),
    ("Pet Shop Boys", "West End Girls"),
    ("New Order", "Blue Monday"),
    ("Eiffel 65", "Blue (Da Ba Dee)"),
    ("Snap!", "Rhythm Is a Dancer"),
    ("Corona", "The Rhythm of the Night"),
    ("Whitney Houston", "I Wanna Dance with Somebody"),
    ("Donna Summer", "Hot Stuff"),
    ("Gloria Gaynor", "I Will Survive"),
    ("Michael Jackson", "Don't Stop 'Til You Get Enough"),
    ("Cyndi Lauper", "Time After Time"),
    ("Madonna", "Into the Groove"),
    ("Queen", "Under Pressure"),
    ("Tim Maia", "Réu Confesso"),
    ("Jorge Ben Jor", "Fio Maravilha"),
    ("Lulu Santos", "Toda Forma de Amor"),
    ("Billy Joel", "We Didn't Start the Fire"),
    # Ampliação de 01/12/2026 (rotação mais cíclica): a lista anterior tinha 36 obras e todo programa sorteava dela.
    ("Stevie Wonder", "Superstition"),
    ("Stevie Wonder", "I Just Called to Say I Love You"),
    ("Marvin Gaye", "Let's Get It On"),
    ("Marvin Gaye", "Sexual Healing"),
    ("Diana Ross", "Upside Down"),
    ("Chic", "Le Freak"),
    ("Earth, Wind & Fire", "Let's Groove"),
    ("Rick James", "Super Freak"),
    ("Prince", "Kiss"),
    ("Prince", "When Doves Cry"),
    ("Whitney Houston", "How Will I Know"),
    ("Lionel Richie", "All Night Long (All Night)"),
    ("Lionel Richie", "Hello"),
    ("Hall & Oates", "Maneater"),
    ("Hall & Oates", "Private Eyes"),
    ("Phil Collins", "In the Air Tonight"),
    ("Toto", "Africa"),
    ("Toto", "Rosanna"),
    ("Journey", "Don't Stop Believin'"),
    ("Foreigner", "I Want to Know What Love Is"),
    ("Survivor", "Eye of the Tiger"),
    ("Bon Jovi", "Livin' on a Prayer"),
    ("Europe", "The Final Countdown"),
    ("Guns N' Roses", "Sweet Child o' Mine"),
    ("Eric Clapton", "Wonderful Tonight"),
    ("Fleetwood Mac", "Go Your Own Way"),
    ("Fleetwood Mac", "Dreams"),
    ("Eagles", "Hotel California"),
    ("The Police", "Every Breath You Take"),
    ("The Police", "Roxanne"),
    ("U2", "With or Without You"),
    ("U2", "One"),
    ("The Cure", "Just Like Heaven"),
    ("The Cure", "Friday I'm in Love"),
    ("Simple Minds", "Don't You (Forget About Me)"),
    ("Duran Duran", "Hungry Like the Wolf"),
    ("Duran Duran", "Rio"),
    ("Spandau Ballet", "True"),
    ("Wham!", "Wake Me Up Before You Go-Go"),
    ("George Michael", "Careless Whisper"),
    ("George Michael", "Faith"),
    ("Culture Club", "Karma Chameleon"),
    ("Eurythmics", "Here Comes the Rain Again"),
    ("Soft Cell", "Tainted Love"),
    ("Kim Wilde", "Kids in America"),
    ("Blondie", "Heart of Glass"),
    ("Blondie", "Call Me"),
    ("Pat Benatar", "Love Is a Battlefield"),
    ("Bonnie Tyler", "Total Eclipse of the Heart"),
    ("Belinda Carlisle", "Heaven Is a Place on Earth"),
    ("Roxette", "It Must Have Been Love"),
    ("Roxette", "Listen to Your Heart"),
    ("Ace of Base", "The Sign"),
    ("Haddaway", "What Is Love"),
    ("2 Unlimited", "No Limit"),
    ("La Bouche", "Be My Lover"),
    ("Backstreet Boys", "I Want It That Way"),
    ("TLC", "No Scrubs"),
    ("Spice Girls", "Wannabe"),
    ("Ricky Martin", "Livin' la Vida Loca"),
    ("Oasis", "Wonderwall"),
    ("Radiohead", "Creep"),
    ("Nirvana", "Smells Like Teen Spirit"),
    ("R.E.M.", "Losing My Religion"),
    ("Sade", "Smooth Operator"),
    ("Seal", "Kiss from a Rose"),
    ("Sinéad O'Connor", "Nothing Compares 2 U"),
    ("Dire Straits", "Sultans of Swing"),
    ("Dire Straits", "Walk of Life"),
    ("Bob Marley & The Wailers", "Is This Love"),
    ("Bob Marley & The Wailers", "No Woman, No Cry"),
    ("Elton John", "I'm Still Standing"),
    ("Rod Stewart", "Da Ya Think I'm Sexy?"),
    ("The Pointer Sisters", "I'm So Excited"),
    ("Kool & The Gang", "Get Down On It"),
    ("Village People", "Y.M.C.A."),
    ("Boney M.", "Rasputin"),
    ("Tim Maia", "Descobridor dos Sete Mares"),
    ("Tim Maia", "Me Dê Motivos"),
    ("Jorge Ben Jor", "Mas Que Nada"),
    ("Roberto Carlos", "Detalhes"),
    ("Roberto Carlos", "Emoções"),
    ("Rita Lee", "Lança Perfume"),
    ("Rita Lee", "Ovelha Negra"),
    ("Os Paralamas do Sucesso", "Alagados"),
    ("Os Paralamas do Sucesso", "Óculos"),
    ("Barão Vermelho", "Pro Dia Nascer Feliz"),
    ("Cazuza", "Exagerado"),
    ("Titãs", "Sonífera Ilha"),
    ("Kid Abelha", "Como Eu Quero"),
    ("Legião Urbana", "Pais e Filhos"),
    ("Legião Urbana", "Será"),
    ("Capital Inicial", "Primeiros Erros (Chove)"),
    ("Engenheiros do Hawaii", "Infinita Highway"),
    ("Lulu Santos", "Como uma Onda"),
    ("Djavan", "Oceano"),
    ("Djavan", "Flor de Lis"),
    ("Gilberto Gil", "Aquele Abraço"),
    ("Marina Lima", "Fullgás"),
    ("Ritchie", "Menina Veneno"),
    ("Blitz", "Você Não Soube Me Amar"),
    ("Ultraje a Rigor", "Inútil"),
    ("Raul Seixas", "Gita"),
    ("Raul Seixas", "Maluco Beleza"),
    ("Elis Regina", "Como Nossos Pais"),
    ("Skank", "Garota Nacional"),
    ("Cássia Eller", "Malandragem"),
    ("Zé Ramalho", "Chão de Giz"),
    ("Zé Ramalho", "Admirável Gado Novo"),
    ("Roupa Nova", "Dona"),
) + tuple(tuple(linha.split(" - ", 1)) for linha in reserva_ampliada.OBRAS.strip().splitlines())

# Fatos editoriais mínimos, com procedência. Não se derivam histórias do ano de
# publicação de um vídeo, nem se preenchem créditos por memória do modelo.
FATOS = (
    ("Like a Prayer", "A produção principal de Like a Prayer é de Madonna e Patrick Leonard; "
     "Bill Bottrell tem crédito em produção adicional e remix.",
     "https://www.madonna.com/products/like-a-prayer-single"),
    ("Time After Time", "Time After Time faz parte do álbum She's So Unusual, de Cyndi Lauper.",
     "https://www.youtube.com/watch?v=7wBgcalM4c4"),
    ("Billie Jean", "Billie Jean faz parte do álbum Thriller, de Michael Jackson.",
     "https://www.michaeljackson.com/albums/thriller/"),
    ("Beat It", "Beat It faz parte do álbum Thriller, de Michael Jackson.",
     "https://www.michaeljackson.com/albums/thriller/"),
    ("Girls Just Want to Have Fun", "Girls Just Want to Have Fun faz parte do álbum She's So Unusual, de Cyndi Lauper.",
     "catálogo da Apple Music (iTunes Search API), conferido em 01/12/2026"),
    ("Take on Me", "Take on Me faz parte do álbum Hunting High and Low, do a-ha.",
     "catálogo da Apple Music (iTunes Search API), conferido em 01/12/2026"),
    ("Never Gonna Give You Up", "Never Gonna Give You Up faz parte do álbum Whenever You Need Somebody, de Rick Astley.",
     "catálogo da Apple Music (iTunes Search API), conferido em 01/12/2026"),
    ("Enjoy the Silence", "Enjoy the Silence faz parte do álbum Violator, do Depeche Mode.",
     "catálogo da Apple Music (iTunes Search API), conferido em 01/12/2026"),
    ("Uptown Girl", "Uptown Girl faz parte do álbum An Innocent Man, de Billy Joel.",
     "catálogo da Apple Music (iTunes Search API), conferido em 01/12/2026"),
    ("Sweet Dreams", "Sweet Dreams faz parte do álbum de mesmo nome, do Eurythmics.",
     "catálogo da Apple Music (iTunes Search API), conferido em 01/12/2026"),
    ("Dancing Queen", "Dancing Queen faz parte do álbum Arrival, do ABBA.",
     "catálogo da Apple Music (iTunes Search API), conferido em 01/12/2026"),
    ("Hot Stuff", "Hot Stuff faz parte do álbum Bad Girls, de Donna Summer.",
     "catálogo da Apple Music (iTunes Search API), conferido em 01/12/2026"),
    ("West End Girls", "West End Girls faz parte do álbum Please, do Pet Shop Boys.",
     "catálogo da Apple Music (iTunes Search API), conferido em 01/12/2026"),
    ("Tempos Modernos", "Tempos Modernos dá nome ao álbum de Lulu Santos.",
     "catálogo da Apple Music (iTunes Search API), conferido em 01/12/2026"),
    ("Another One Bites the Dust", "Another One Bites the Dust faz parte do álbum The Game, do Queen.",
     "catálogo da Apple Music (iTunes Search API), conferido em 01/12/2026"),
    ("Believe", "Believe dá nome ao álbum de Cher.",
     "catálogo da Apple Music (iTunes Search API), conferido em 01/12/2026"),
    ("Everybody Wants To Rule The World", "Everybody Wants To Rule The World faz parte do álbum Songs from the Big Chair, do Tears For Fears.",
     "catálogo da Apple Music (iTunes Search API), conferido em 01/12/2026"),
    ("Tempo Perdido", "Tempo Perdido faz parte do álbum Dois, da Legião Urbana.",
     "catálogo da Apple Music (iTunes Search API), conferido em 01/12/2026"),
    ("Walking on Broken Glass", "Walking on Broken Glass faz parte do álbum Diva, de Annie Lennox.",
     "catálogo da Apple Music (iTunes Search API), conferido em 01/12/2026"),
    ("Blue (Da Ba Dee)", "Blue (Da Ba Dee) faz parte do álbum Europop, do Eiffel 65.",
     "catálogo da Apple Music (iTunes Search API), conferido em 01/12/2026"),
    ("Don't Stop 'Til You Get Enough", "Don't Stop 'Til You Get Enough faz parte do álbum Off the Wall, de Michael Jackson.",
     "catálogo da Apple Music (iTunes Search API), conferido em 01/12/2026"),
)


def ativo(programa) -> bool:
    """Regras editoriais do formato (fatos verificados, repetição, tom): perfil `musical_curado` ou o alias legado."""
    from app.live.formatos import formato_do_programa
    return formato_do_programa(programa).id == ID


def repertorio_curado(programa) -> bool:
    """Seleção só do repertório aprovado, sem busca aberta nem classificadores de gênero (mais barato e previsível).

    Exige lista própria (`musicas_permitidas`) ou o perfil legado `flashback`, que traz a reserva de clássicos.
    Um programa `musical_curado` sem lista segue a busca normal, mantendo as regras editoriais."""
    if not ativo(programa):
        return False
    return bool(getattr(programa, "musicas_permitidas", None)) \
        or getattr(programa, "perfil_programacao", "") == PERFIL_LEGADO_FLASHBACK


# Acima disso a lista não vai inteira para o LLM: quem escolhe a faixa é o código, e centenas de obras em toda
# chamada só custariam tokens.
MAX_OBRAS_NO_PROMPT = 60


def _repertorio_extenso(programa) -> bool:
    return repertorio_curado(programa) and len(programa.musicas_permitidas or []) > MAX_OBRAS_NO_PROMPT


def repertorio_para_prompt(programa) -> str:
    """Texto do repertório no prompt do locutor."""
    from app.util.texto import lista_ou
    if _repertorio_extenso(programa):
        return (f"repertório curado da rádio com {len(programa.musicas_permitidas)} obras; "
                "a faixa de cada entrada vem confirmada nas informações")
    return lista_ou(programa.musicas_permitidas, "sem lista fixa de músicas")


def permitidos_para_classificar(programa) -> list[str]:
    """Músicas ou artistas permitidos para o classificador de pedidos: com repertório extenso, só os artistas."""
    obras = list(programa.musicas_permitidas or [])
    if not _repertorio_extenso(programa):
        return obras
    return list(dict.fromkeys(obra.split(" - ", 1)[0] for obra in obras))


def artista_da_faixa(titulo: str, canal: str) -> str:
    canal = re.sub(r"\s*(?:-\s*Topic|VEVO|Official|Oficial)\s*$", "", canal, flags=re.I).strip()
    return normalizar(canal or titulo.split(" - ", 1)[0]).replace(" ", "")


def contexto_de_fatos(ctx) -> tuple[str, ...]:
    """Histórico recente mais a faixa confirmada do bloco: o fato verificado de uma música vale já no anúncio dela,
    antes de ela aparecer em qualquer fala do histórico."""
    faixa = getattr(getattr(ctx, "musica", None), "confirmada", None)
    extra = (f"{faixa.artista} {faixa.titulo}",) if faixa is not None else ()
    # Faixa anunciada que não tocou não libera fato sobre ela.
    return (*(re.sub(r"\[Anunciada e não tocou: .+?\]", "", linha) for linha in ctx.memoria.historico), *extra)


def instrucao_editorial(ctx) -> list[str]:
    if not ativo(ctx.programa):
        return []
    historico = " ".join(contexto_de_fatos(ctx))
    linhas = [
        "DIREÇÃO DO MUSICAL COM CURADORIA: uma intenção e uma ideia por entrada; música é o centro.",
        "Anúncio de música é um link de rádio: pode abrir reagindo à faixa anterior e sempre diz artista e título "
        "confirmados, uma vez, como entrada da música; nunca só os dois nomes. Identificação contém só rádio, "
        "frequência e programa.",
        "Não transforme toda entrada em história de pista ou lista de locais de trabalho. "
        "Referência local só quando acrescentar algo. Não afirme público lotado, demanda ou participação inexistente.",
        "Transição pode começar direto no assunto. Não force callback, 'e já que', 'e falando' ou 'olha só'.",
        "Uma curiosidade por comentário. Ano de upload ou remaster NÃO é data de lançamento da canção. "
        "Só atribua ano, álbum, autoria, produção ou história quando constar dos fatos verificados abaixo. "
        "Ao usar um fato histórico, use exatamente a frase verificada, sem acrescentar créditos ou datas. "
        "Sem fato verificado, converse sobre a experiência de ouvir, sem inventar bastidor ou memória pessoal.",
        "Não anuncie música nos comentários: citar uma obra não a acrescenta à fila.",
        "Convide à participação somente no bloco de chamada, com uma pergunta concreta. "
        "Nos comentários e demais blocos, não faça pergunta ao ouvinte nem mencione o WhatsApp: "
        "feche com uma observação musical completa, sem prometer uma faixa não confirmada. "
        "Não repita convite no anúncio seguinte e não diga que há mensagens sem dados reais.",
    ]
    funcoes = (
        "Entre direto numa observação concreta sobre ritmo, timbre ou interpretação, sem inventar bastidores.",
        "Abra com uma imagem cotidiana breve ligada à experiência de ouvir, sem presumir a vida do ouvinte.",
        "Comece pelo contraste musical entre a faixa anterior e a atual, somente quando ambas estiverem confirmadas.",
    )
    linhas.append("Composição desta entrada: " + funcoes[getattr(ctx, "total_falas", 0) % len(funcoes)])
    linhas.append("Varie a primeira construção; evite iniciar repetidamente com 'Esse' ou 'Essa'. Preserve a voz do locutor.")
    repetidas = [expressao for expressao in ("pista", "malharia", "olha só", "e já que", "no volante")
                 if normalizar(historico).count(normalizar(expressao)) >= 2]
    tempo, programa_id = getattr(ctx, "tempo", None), getattr(ctx.programa, "id", None)
    if tempo is not None and programa_id is not None:
        repetidas += [e for e in bordoes.saturadas(programa_id, tempo.instante) if e not in repetidas]
    if repetidas:
        linhas.append("Evite nesta entrada as expressões já repetidas: " + ", ".join(repetidas) + ".")
    dias = getattr(ctx.programa, "dias_semana", []) or list(range(7))
    nomes = ("segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo")
    linhas.append("Grade cadastrada, não invente outra frequência: " + ", ".join(nomes[d] for d in dias)
                  + f"; das {ctx.programa.horario_inicio:%H:%M} às {ctx.programa.horario_fim:%H:%M}.")
    linhas.append("Não diga 'segunda metade' antes da metade real da duração; evite marcos desnecessários.")
    fatos = [f"{fato} Fonte: {fonte}" for titulo, fato, fonte in FATOS
             if normalizar(titulo) in normalizar(historico)]
    linhas.append("Fatos verificados para esta entrada: " + (" ".join(fatos) if fatos else "nenhum."))
    return linhas


def avisos_editoriais(fala: str, historico: tuple[str, ...], saturadas_na_hora: tuple[str, ...] = ()) -> list[str]:
    """Uma reescrita compartilhada corrige repetição; nunca acrescenta chamadas ao LLM."""
    recentes = normalizar(" ".join(historico))
    atual = normalizar(fala)
    repetidas = [t for t in ("pista", "malharia", "olha so", "e ja que", "no volante")
                 if recentes.count(t) >= 2 and t in atual]
    repetidas += [e for e in bordoes.na_fala(fala, tuple(x for x in saturadas_na_hora if " " in x))
                  if normalizar(e) not in repetidas]
    avisos = ["Reescreva sem as expressões já saturadas: " + ", ".join(repetidas)] if repetidas else []
    recentes = [f for f in historico if re.sub(r"\[[^\]]+\]", "", f).strip()]
    if len(recentes) >= 4 and formula_abertura(fala) == "demonstrativo" \
            and sum(formula_abertura(f) == "demonstrativo" for f in recentes) / len(recentes) >= 0.25:
        avisos.append("A abertura com 'Esse/Essa' já atingiu 25% das entradas recentes. Reescreva começando direto pela ideia.")
    fecho = frase_de_fecho_repetida(fala, historico)
    if fecho:
        avisos.append(f"A frase final '{fecho}' já foi dita neste programa. Feche esta entrada com outra ideia, "
                      "sem bordão repetido.")
    return avisos


def formula_abertura(fala: str) -> str:
    limpo = normalizar(re.sub(r"\[[^\]]+\]", "", fala)).strip()
    return "demonstrativo" if re.match(r"^(esse|essa|esses|essas)\b", limpo) else "outra"


def _frases(texto: str) -> list[str]:
    limpo = re.sub(r"\[[^\]]+\]", "", texto)
    return [f.strip() for f in re.split(r"(?<=[.!?])\s+", limpo) if f.strip()]


def frase_de_fecho_repetida(fala: str, historico: tuple[str, ...], janela: int = 8) -> str | None:
    """Última frase da fala quando ela (ou uma frase curta de fecho) já aparece nas falas recentes.

    Em 30/11/2026 'Aumenta esse volume que essa é clássica!' fechou quatro anúncios de música numa hora. Frases
    de uma ou duas palavras ('Manda ver!') só contam quando repetem exatamente a mesma frase."""
    frases = _frases(fala)
    if not frases:
        return None
    ultima = frases[-1]
    chave = normalizar(ultima)
    if len(chave.split()) < 3:
        return None
    for anterior in historico[-janela:]:
        if any(normalizar(f) == chave for f in _frases(anterior)):
            return ultima
    return None


def restringir_fatos(fala: str, historico: tuple[str, ...], nome_programa: str) -> str:
    """Depois da reescrita, retira alegações históricas sem apoio no banco editorial.

    Não tenta confirmar uma história com outra inferência do modelo. As frases
    verificadas são literais para não confundir produtor principal e remix.
    """
    contexto = normalizar(" ".join(historico))
    permitidos = {normalizar(fato) for titulo, fato, _ in FATOS if normalizar(titulo) in contexto}
    alegacao = re.compile(r"\b(19\d{2}|20\d{2}|mil novecentos|dois mil|album|disco de|"
                         r"produz\w*|producao|produtor\w*|compos\w*|lanc\w*|grav\w*|premi\w*|grammy|"
                         r"fundad\w*|vendeu|paradas|vezes por semana|nasceu|nasceram|dizem que|conta-se|"
                         r"inspirad\w*|escrit[ao]|escreveu|abre o disco|abre o album|faixa que abre|primeira faixa|"
                         r"foi feita|foi feito|viagem de)\b")
    frases = re.split(r"(?<=[.!?])\s+", fala)
    seguras = []
    removida_antes = False
    for f in frases:
        if alegacao.search(normalizar(f)) and normalizar(re.sub(r"\[[^\]]+\]", "", f)) not in permitidos:
            removida_antes = True
            continue
        # Sobra de frase cortada ("Gore.", "Escrita por Martin."): fragmento curto e sem exclamação logo depois
        # de uma frase removida não tem sentido sozinho.
        if removida_antes and len(f.split()) <= 2 and not f.rstrip().endswith(("!", "?")):
            continue
        removida_antes = False
        seguras.append(f)
    resultado = " ".join(seguras).strip()
    if len(resultado.split()) < 5:
        resultado = f"Um refrão conhecido muda o ritmo do dia. A seleção de clássicos continua no {nome_programa}."
    return resultado


def candidatos(programa, artistas_recentes: set[str], titulos_tocados: set[str]) -> list[tuple[str, str]]:
    from app.live.music import titulo_ja_tocado
    from app.live.classificacao import de

    def fora_do_flashback(artista: str, titulo: str) -> bool:
        if getattr(programa, "perfil_programacao", "") != PERFIL_LEGADO_FLASHBACK:
            return False
        ficha = de(artista, titulo)
        if not ficha:
            return True
        genero = normalizar(ficha["genero"] or "")
        ano = ficha["ano"] or ""
        return any(estilo in genero for estilo in ("samba", "pagode")) or not (ano.isdigit() and 1970 <= int(ano) <= 1999)

    itens = []
    for entrada in getattr(programa, "musicas_permitidas", []) or []:
        if " - " in entrada:
            itens.append(tuple(entrada.split(" - ", 1)))
    if not itens and getattr(programa, "perfil_programacao", "") == PERFIL_LEGADO_FLASHBACK:
        itens = list(RESERVA)
    return [(a, t) for a, t in itens if not fora_do_flashback(a, t) and not titulo_ja_tocado(t, titulos_tocados)
            and normalizar(a).replace(" ", "") not in artistas_recentes]


ROTACAO_DIAS = 30  # janela do histórico (todos os programas da rádio) que define "tocada há mais tempo"
_MIN_CARACTERES_CONTENCAO = 6


def ultima_execucao(titulo: str, ultimas: dict) -> int | None:
    """Dia (ordinal) em que a obra tocou pela última vez, ou None se não consta da janela.

    `ultimas` mapeia título normalizado (ver app.live.music._titulo_normalizado) ao último instante em que tocou. A
    mesma obra aparece com 'sotaque' diferente (título do vídeo × título canônico), por isso também casa por contenção
    de palavras inteiras, como `titulo_ja_tocado`."""
    from app.live.music import _titulo_normalizado
    chave = _titulo_normalizado(titulo)
    if not chave or not ultimas:
        return None
    if chave in ultimas:
        return ultimas[chave].toordinal()
    alvo = f" {chave} "
    dias = []
    for outro, quando in ultimas.items():
        if not outro:
            continue
        menor, maior = sorted((alvo, f" {outro} "), key=len)
        if len(menor.strip()) >= _MIN_CARACTERES_CONTENCAO and menor in maior:
            dias.append(quando.toordinal())
    return max(dias) if dias else None


def ordenar_por_rotacao(pool: list[tuple[str, str]], ultimas: dict) -> list[tuple[str, str]]:
    """Rotação cíclica: quem nunca tocou na janela vem primeiro, depois quem tocou há mais tempo.

    A granularidade é o dia: obras que tocaram no mesmo dia empatam e saem em ordem aleatória, para a sequência não
    ficar mecânica. Antes do ciclo fechar nenhuma obra volta; fechado, recomeça pela mais antiga."""
    import random
    embaralhado = list(pool)
    random.shuffle(embaralhado)
    return sorted(embaralhado, key=lambda c: ultima_execucao(c[1], ultimas) or 0)


def pedido_aprovado(programa, query: str) -> tuple[str, str] | None:
    solicitado = normalizar(query)
    for artista, titulo in candidatos(programa, set(), set()):
        if solicitado in {normalizar(titulo), normalizar(f"{artista} {titulo}"), normalizar(f"{titulo} {artista}")}:
            return artista, titulo
    return None
