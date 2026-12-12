"""Prévia sem geração paga, usando o mesmo espelho e seleção de peças do player."""
import datetime
from zoneinfo import ZoneInfo

from app.live.formatos import formato_do_programa
from app.live.relogio import CONFIG_PADRAO, Ocorrencia, _Decisao, montar_espelho, _duracao_programa_min, eh_feriado


def previa(programa, relogio, data, timezone, pecas, cfg=CONFIG_PADRAO):
    inicio = datetime.datetime.combine(data, programa.horario_inicio, ZoneInfo(timezone))
    inicio = inicio.astimezone(datetime.timezone.utc)
    ocorrencia = Ocorrencia(inicio, inicio + datetime.timedelta(minutes=_duracao_programa_min(programa)), data)
    feriado = eh_feriado(data, programa)
    if feriado and relogio.em_feriado == "sem_relogio":
        return {"programa_id": programa.id, "data": data.isoformat(),
                "avisos": ["Feriado: o programa seguirá a estrutura de blocos, sem relógio."], "etapas": []}
    espelho = montar_espelho(relogio, ocorrencia, cfg, pecas=pecas, eh_feriado=feriado)
    decisao = _Decisao(espelho, ocorrencia, inicio, formato_do_programa(programa), None, set(), pecas, cfg)
    avisos, etapas = [], []
    if not pecas.patrocinadores:
        avisos.append("Nenhum patrocinador ativo vinculado: os intervalos serão substituídos por música.")
    elif not any(e.evento.tipo == "intervalo" for e in espelho):
        avisos.append("Há patrocinadores vinculados, mas o relógio não tem janela comercial.")
    for etapa in espelho:
        itens = []
        if etapa.tipo_efetivo == "intervalo":
            itens = [{"chave": chave, "tipo": tipo, "id": p.id, "nome": p.nome, "duracao_s": p.duracao_s}
                     for chave, tipo, p in decisao._itens_do_intervalo(etapa)]
            for papel, pool in (("ida", pecas.vinhetas_ida_intervalo), ("volta", pecas.vinhetas_volta_intervalo)):
                if not pool:
                    avisos.append(f"Janela {etapa.chave}: falta vinheta de {papel} do intervalo.")
        elif etapa.regra.modo == "pecas":
            for chave, tipo, valor in decisao._pecas_da_etapa(etapa):
                if tipo == "vinheta":
                    itens.append({"chave": chave, "tipo": tipo, "id": valor.id, "nome": valor.nome, "duracao_s": valor.duracao_s})
                else:
                    bloco, unidade, primeira = valor
                    minimo, maximo, _ = decisao.unidade(unidade, bloco, primeira and etapa.hora == 0)
                    itens.append({"chave": chave, "tipo": bloco, "duracao_min_s": minimo, "duracao_max_s": maximo})
            if etapa.tipo_efetivo == "encerramento" and pecas.vinheta_encerramento_s:
                itens.append({"tipo": "vinheta_encerramento", "duracao_s": pecas.vinheta_encerramento_s})
        necessario = sum(i.get("duracao_s", i.get("duracao_min_s", 0)) for i in itens)
        if necessario > etapa.duracao_s:
            avisos.append(f"Etapa {etapa.chave}: peças exigem {necessario:g} s; janela tem {etapa.duracao_s:g} s.")
        etapas.append({"chave": etapa.chave, "inicio": etapa.inicio.isoformat(), "fim": etapa.fim.isoformat(),
                       "inicio_local": etapa.inicio.astimezone(ZoneInfo(timezone)).isoformat(),
                       "tipo_configurado": etapa.evento.tipo, "tipo_efetivo": etapa.tipo_efetivo,
                       "hard_time": etapa.hard_time, "tolerancia_s": cfg.tolerancia_hard_time_s if etapa.hard_time else None,
                       "duracao_s": etapa.duracao_s, "duracao_min_pecas_s": necessario, "pecas": itens})
    return {"programa_id": programa.id, "data": data.isoformat(), "avisos": avisos, "etapas": etapas}
