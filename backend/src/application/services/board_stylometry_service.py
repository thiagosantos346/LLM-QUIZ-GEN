# SPDX-License-Identifier: AGPL-3.0-only
"""Board stylometry ('Escritor Gêmeo'), item-writing methodologies, and question X-ray service."""

from __future__ import annotations

import logging
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from typing import Any

from src.application.services.role_based_llm_router import RoleBasedLlmRouter
from src.domain import (
    ExtractedQuestion,
    ILlmJsonGatewayPort,
    IQuestionRepository,
    PipelineRole,
)
from src.infrastructure.llm.llm_json_gateway import LlmJsonGateway

logger = logging.getLogger(__name__)

_WORD_RE = re.compile(r"[a-z0-9]{4,}")
_CODE_OR_TABLE_RE = re.compile(
    r"(?:```|\|\s*---|\bSELECT\b|\bFROM\b|\bimport\s+\w+|\bdef\s+\w+|\bclass\s+\w+|\bCREATE\s+TABLE\b)",
    re.IGNORECASE,
)
_ITEMS_RE = re.compile(r"(?:^|\n)\s*(?:I\.|II\.|III\.|\(\s*\)\s)", re.MULTILINE)
_CASE_CLUE_RE = re.compile(
    r"\b(?:determinad[oa]|servidor|analista|munic[íi]pio\s+alfa|estado\s+beta|"
    r"sociedade\s+empres[áa]ria|considere\s+a\s+seguinte\s+situa[çc][ãa]o|"
    r"situa[çc][ãa]o\s+hipot[ée]tica|empresa\s+\w+|órg[ãa]o\s+p[úu]blico)\b",
    re.IGNORECASE,
)
_NEG_COMMAND_RE = re.compile(
    r"\b(?:incorret[oa]|exceto|exce[çc][ãa]o|n[ãa]o\s+(?:corresponde|indica|constitui|se\s+aplica))\b",
    re.IGNORECASE,
)
_COMMAND_PHRASE_RE = re.compile(
    r"(?:assinale\s+a\s+(?:alternativa|op[çc][ãa]o|afirmativa)\s+[^.\n:]{4,60}|"
    r"[ée]\s+correto\s+afirmar\s+que|"
    r"est[áa]\s+correto\s+o\s+que\s+se\s+afirma\s+em|"
    r"julgue\s+os\s+itens\s+[^.\n:]{3,40}|"
    r"as\s+afirmativas\s+s[ãa]o,\s+respectivamente)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ItemWritingMethodology:
    id: str
    name: str
    reference: str
    summary: str
    prompt_instruction: str
    default_enabled: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "reference": self.reference,
            "summary": self.summary,
            "prompt_instruction": self.prompt_instruction,
            "default_enabled": self.default_enabled,
        }


ITEM_WRITING_METHODOLOGIES: tuple[ItemWritingMethodology, ...] = (
    ItemWritingMethodology(
        id="correct_first_derivation",
        name="Derivação a partir da Correta",
        reference="Haladyna & Downing / Engenharia de Distratores",
        summary=(
            "Elabora primeiro a alternativa correta irrefutável e deriva cada distrator "
            "diretamente dela com alterações sutis (negação parcial de item composto, inversão "
            "de causa/efeito ou troca de termo técnico), mantendo extensão homogênea (±20%)."
        ),
        prompt_instruction=(
            "MÉTODO OBRIGATÓRIO DE DISTRATORES (DERIVAÇÃO A PARTIR DA CORRETA): "
            "1) Redija primeiro a alternativa CORRETA completa e tecnicamente irrefutável. "
            "2) Derive CADA alternativa incorreta modificando sutilmente a estrutura da correta "
            "(ex.: se depende de 2 condições verdadeiras, negue/inverta apenas metade; troque "
            "um termo técnico adjacente; altere um quantificador ou exceção). "
            "3) Mantenha TODAS as alternativas com extensão similar (±20% do tamanho da correta) "
            "e paralelismo sintático rigoroso."
        ),
        default_enabled=True,
    ),
    ItemWritingMethodology(
        id="tri_high_discrimination",
        name="Calibragem Psicométrica TRI (Parâmetro a)",
        reference="Teoria da Resposta ao Item (TRI) & Haladyna-Rodríguez",
        summary=(
            "Maximiza a discriminação entre quem domina o tema e quem chuta: proíbe "
            "'todas/nenhuma das anteriores', remove pistas gramaticais e garante exclusão mútua."
        ),
        prompt_instruction=(
            "CALIBRAGEM PSICOMÉTRICA (TRI): elimine qualquer pista gramatical ou de extensão, "
            "PROÍBA 'todas as anteriores' e 'nenhuma das anteriores', garanta que apenas uma "
            "alternativa seja defensável e que cada distrator represente um erro conceitual "
            "real de candidatos de nível intermediário."
        ),
        default_enabled=True,
    ),
    ItemWritingMethodology(
        id="case_vignette",
        name="Situação-Problema / Estudo de Caso (Vignette)",
        reference="NBME Item-Writing Guide & Padrão FGV",
        summary=(
            "Constrói um cenário técnico realista (órgão público, equipe de TI, auditoria) "
            "que exige aplicar e analisar o conceito, impedindo decoreba literal."
        ),
        prompt_instruction=(
            "FORMATO SITUAÇÃO-PROBLEMA (NBME/FGV): construa um caso prático realista em um "
            "órgão público ou projeto técnico, com dados concretos que precisem ser analisados "
            "para responder ao comando final (evite perguntas de definição pura)."
        ),
        default_enabled=False,
    ),
    ItemWritingMethodology(
        id="assertion_reason_items",
        name="Proposições Múltiplas (I, II, III / V ou F)",
        reference="Itens Complexos de Julgamento Combinado",
        summary=(
            "Apresenta 3 ou 4 assertivas independentes (I, II, III ou parênteses V/F) onde "
            "cada assertiva testa uma nuance ou exceção diferente do mesmo tópico."
        ),
        prompt_instruction=(
            "FORMATO ASSERTIVAS I, II, III: formule 3 ou 4 proposições numeradas (I., II., III.) "
            "com pegadinhas sutis em pelo menos duas delas, exigindo julgar cada proposição "
            "isoladamente antes de escolher a combinação correta nas alternativas."
        ),
        default_enabled=False,
    ),
    ItemWritingMethodology(
        id="exception_reversal",
        name="Inversão de Exceção e Restritores",
        reference="Padrão Literal-Semântico (FCC / CEBRASPE)",
        summary=(
            "Explora condições de contorno, exceções legais/técnicas e palavras restritivas "
            "('apenas', 'salvo', 'vedado', 'exclusivamente') que separam leitura rasa de domínio."
        ),
        prompt_instruction=(
            "TÉCNICA DE EXCEÇÕES E RESTRITORES: teste condições de contorno, exceções à regra "
            "geral e precisão terminológica; construa distratores que apliquem a regra geral "
            "a uma exceção ou troquem termos quase sinônimos com efeitos técnicos distintos."
        ),
        default_enabled=False,
    ),
    ItemWritingMethodology(
        id="code_table_artifact",
        name="Artefato Técnico (Código, SQL, Tabela ou Fórmula)",
        reference="Avaliação Autêntica em TI & Exatas",
        summary=(
            "Embute um trecho de código (Python/SQL/JSON), tabela de decisão ou fórmula "
            "matemática no enunciado, exigindo rastreamento e análise técnica real."
        ),
        prompt_instruction=(
            "ARTEFATO TÉCNICO NO ENUNCIADO: inclua um bloco de código (Python/SQL/pseudocódigo), "
            "tabela comparativa ou matriz/fórmula em Markdown/KaTeX que seja indispensável "
            "para deduzir a resposta correta."
        ),
        default_enabled=False,
    ),
    ItemWritingMethodology(
        id="key_feature_decision",
        name="Decisão Crítica (Key-Feature Problem)",
        reference="Bordage & Page — Key-Feature Assessment",
        summary=(
            "Foca no ponto crítico de decisão arquitetural, de segurança ou de governança "
            "onde a escolha errada gera falha grave no cenário descrito."
        ),
        prompt_instruction=(
            "KEY-FEATURE PROBLEM: estruture o enunciado em torno de uma decisão crítica "
            "(arquitetura, segurança, controle ou modelagem) em que duas ou mais alternativas "
            "parecem boas em teoria, mas apenas uma resolve o gargalo/restrição principal."
        ),
        default_enabled=False,
    ),
)

_METHODOLOGY_BY_ID: dict[str, ItemWritingMethodology] = {
    m.id: m for m in ITEM_WRITING_METHODOLOGIES
}


@dataclass(frozen=True)
class CuratedBoardDna:
    board: str
    display_name: str
    alternative_count: int
    writing_persona: str
    structural_signature: tuple[str, ...]
    trap_patterns: tuple[str, ...]
    ai_twin_instructions: tuple[str, ...]
    student_counter_strategy: tuple[str, ...]


_CURATED_BOARD_DNA: dict[str, CuratedBoardDna] = {
    "FGV": CuratedBoardDna(
        board="FGV",
        display_name="FGV Conhecimento",
        alternative_count=5,
        writing_persona=(
            "Narrativa aplicada e analítica: cria personagens ('João, analista do órgão Alfa') "
            "e situações-problema reais para testar aplicação crítica e interpretação de nuances."
        ),
        structural_signature=(
            "Enunciados médios a longos com contextualização prática ou estudo de caso.",
            "Uso frequente de assertivas I, II, III e comando negativo ('à exceção de uma').",
            "Em TI/Dados, traz trechos de código Python/SQL, tabelas de decisão e diagramas.",
        ),
        trap_patterns=(
            "Alternativa verdadeira em outro contexto, mas incompatível com o cenário narrado.",
            "Meia-verdade: primeira metade da frase impecável e segunda metade invertida.",
            "Troca sutil de conceitos vizinhos (ex.: precisão vs recall; autenticar vs autorizar).",
            "Extrapolações baseadas no senso comum que contrariam a documentação oficial.",
        ),
        ai_twin_instructions=(
            "Abra com uma situação-problema concreta em órgão público ou equipe técnica.",
            "Evite decoreba pura; obrigue o candidato a cruzar 2 conceitos para decidir.",
            "Derive os 4 distratores da correta alterando 1 premissa ou invertendo parte da frase.",
        ),
        student_counter_strategy=(
            "Leia o comando final antes do caso para saber qual detalhe buscar no texto.",
            "Desconfie de alternativas que começam muito certas — leia até a última palavra.",
            "Em FGV, a correta costuma ser a única que respeita TODAS as restrições do caso.",
        ),
    ),
    "FCC": CuratedBoardDna(
        board="FCC",
        display_name="Fundação Carlos Chagas (FCC)",
        alternative_count=5,
        writing_persona=(
            "Formal, objetiva e cirúrgica: cobra precisão conceitual, letra normativa e "
            "doutrina clássica sem rodeios, punindo quem estudou apenas por resumos vagos."
        ),
        structural_signature=(
            "Enunciados diretos, enxutos e com vocabulário técnico-jurídico rigoroso.",
            "Cinco alternativas (A–E) curtas/médias, muito simétricas em tamanho e sintaxe.",
            "Comandos clássicos: 'É correto afirmar que', 'Considere as afirmações abaixo'.",
        ),
        trap_patterns=(
            "Cópia quase literal da norma trocando 1 palavra-chave (prazo, verbo ou competência).",
            "Inversão entre conceitos irmãos (privativa vs exclusiva; vinculada vs discricionária)",
            "Inserção de restritores indevidos ('somente', 'sempre', 'vedado em qualquer caso').",
            "Mistura de atributos de dois institutos ou algoritmos na mesma alternativa.",
        ),
        ai_twin_instructions=(
            "Mantenha enunciado enxuto, impessoal e tecnicamente preciso.",
            "Construa 5 alternativas com estrutura gramatical paralela e tamanhos muito próximos.",
            "Crie distratores alterando termos restritivos, prazos ou trocando polos de relação.",
        ),
        student_counter_strategy=(
            "Compare as alternativas lado a lado: a FCC varia apenas 1 termo crucial entre elas.",
            "Marque palavras absolutas ('sempre', 'nunca', 'exclusivamente') e confira a exceção.",
            "Se duas alternativas forem quase opostas, a correta frequentemente está entre elas.",
        ),
    ),
    "CEBRASPE": CuratedBoardDna(
        board="CEBRASPE",
        display_name="CEBRASPE (CESPE)",
        alternative_count=2,
        writing_persona=(
            "Proposições declarativas secas e de alta precisão (Certo/Errado), onde um único "
            "desvio conceitual invalida o item inteiro sob penalidade de erro."
        ),
        structural_signature=(
            "Texto-base curto ('Acerca de X, julgue os itens subsequentes') + assertivas diretas.",
            "Duas opções: A) Certo e B) Errado.",
            "Alta densidade conceitual por frase; mistura regra geral com exceção específica.",
        ),
        trap_patterns=(
            "Item 90% verdadeiro com um único erro sutil no fechamento da frase.",
            "Generalização indevida de uma exceção (ou omissão de requisito obrigatório).",
            "Troca silenciosa de sujeito/objeto ou de sentido de causalidade.",
        ),
        ai_twin_instructions=(
            "Formule uma assertiva declarativa única, objetiva e sem ambiguidade.",
            "Se o gabarito for Errado, torne 80% da frase verdadeira e insira 1 erro preciso.",
        ),
        student_counter_strategy=(
            "Quebre a assertiva em blocos (sujeito + verbo + condição + exceção) e valide cada um.",
            "Um único erro torna TODO o item Errado — não complete mentalmente o que falta.",
            "Atenção a restritores ('apenas', 'somente', 'prescinde de', 'independe de').",
        ),
    ),
    "IBFC": CuratedBoardDna(
        board="IBFC",
        display_name="IBFC",
        alternative_count=5,
        writing_persona=(
            "Didática e conceitual, misturando definições diretas com preenchimento de lacunas "
            "e itens de verdadeiro/falso."
        ),
        structural_signature=(
            "Enunciados curtos a médios com comando claro ('Assinale a alternativa correta').",
            "Uso frequente de lacunas ('Assinale a alternativa que preenche corretamente...').",
        ),
        trap_patterns=(
            "Troca de ordem em lacunas ou inversão de siglas/conceitos correlatos.",
            "Alternativas com termos parecidos foneticamente ou conceitualmente.",
        ),
        ai_twin_instructions=(
            "Use enunciado claro e direto com foco em distinção conceitual precisa.",
            "Derive os distratores invertendo termos ou trocando propriedades de conceitos irmãos.",
        ),
        student_counter_strategy=(
            "Em questões de lacunas, elimine primeiro pela lacuna mais segura.",
            "Leia com calma comandos negativos ('NÃO é correto', 'INCORRETA').",
        ),
    ),
    "FUMARC": CuratedBoardDna(
        board="FUMARC",
        display_name="FUMARC",
        alternative_count=4,
        writing_persona=(
            "Objetiva e técnica, com forte apego a definições formais e classificação de conceitos."
        ),
        structural_signature=(
            "Quatro alternativas (A–D) concisas e equilibradas.",
            "Frequente uso de 'EXCETO' e proposições I, II, III.",
        ),
        trap_patterns=(
            "Inversão de características entre categorias ou camadas técnicas.",
            "Inclusão de exceção como se fosse regra geral.",
        ),
        ai_twin_instructions=(
            "Elabore enunciado conciso com 4 alternativas homogêneas.",
            "Use inversões conceituais sutis nos distratores.",
        ),
        student_counter_strategy=(
            "Destaque imediatamente palavras como 'EXCETO' ou 'INCORRETO' no comando.",
            "Elimine alternativas que misturam categorias distintas.",
        ),
    ),
    "VUNESP": CuratedBoardDna(
        board="VUNESP",
        display_name="VUNESP",
        alternative_count=5,
        writing_persona=(
            "Clara e pragmática: combina pequenos casos cotidianos com literalidade normativa "
            "e precisão terminológica."
        ),
        structural_signature=(
            "Enunciados diretos com contextualização curta e 5 alternativas bem balanceadas.",
            "Cobra detalhes práticos de normas, procedimentos e ferramentas.",
        ),
        trap_patterns=(
            "Alteração de prazos, percentuais ou competências específicas.",
            "Substituição de um termo técnico por outro plausível do mesmo domínio.",
        ),
        ai_twin_instructions=(
            "Crie um mini-cenário objetivo seguido de 5 alternativas paralelas.",
            "Derive os distratores alterando um detalhe factual ou técnico específico.",
        ),
        student_counter_strategy=(
            "Confirme prazos, exceções e sujeitos ativos/passivos antes de marcar.",
            "Compare alternativas semelhantes para localizar a palavra que diferencia a correta.",
        ),
    ),
}

_TWIN_WRITER_SYSTEM = (
    "Você é um pesquisador especialista em estilometria de bancas de concursos públicos "
    "brasileiros e psicometria (Haladyna & Downing, TRI). "
    "Analise as métricas estatísticas reais e as questões-exemplo fornecidas do banco do usuário "
    "para sintetizar um guia prático do 'Escritor Gêmeo' da banca.\n"
    "Responda EXCLUSIVAMENTE em JSON válido com as chaves:\n"
    '{"writing_persona": "...", "vocabulary_patterns": ["..."], '
    '"trap_mechanics": ["..."], "distractor_playbook": ["..."], '
    '"student_counter_strategy": ["..."]}.'
)

_QUESTION_XRAY_SYSTEM = (
    "Você é um auditor psicométrico e treinador de concursos públicos (FGV, FCC, CEBRASPE). "
    "Faça o Raio-X completo da questão fornecida: identifique o estilo predominante de banca, "
    "o formato do enunciado, as armadilhas cognitivas de cada alternativa incorreta, "
    "eventuais falhas de elaboração (viés de tamanho, pista gramatical) e uma estratégia "
    "prática de como o candidato deve abordar e vencer esse tipo de questão no simulado.\n"
    "Responda EXCLUSIVAMENTE em JSON válido:\n"
    '{"detected_style": "...", "question_format": "...", '
    '"difficulty_estimate": "Fácil|Média|Difícil", "command_analysis": "...", '
    '"alternative_breakdown": [{"letter": "A", "role": "Gabarito|Distrator", '
    '"trap_type": "...", "analysis": "..."}], "psychometric_alerts": ["..."], '
    '"solving_strategy": ["..."]}.'
)


def _normalize_tokens(text: str) -> set[str]:
    nfd = unicodedata.normalize("NFD", text)
    ascii_low = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn").lower()
    return set(_WORD_RE.findall(ascii_low))


def _canonical_board(board: str) -> str:
    up = (board or "").strip().upper()
    if "CESPE" in up or "CEBRASPE" in up:
        return "CEBRASPE"
    for key in _CURATED_BOARD_DNA:
        if key in up:
            return key
    return up or "FGV"


class BoardStylometryService:
    """Mines real bank questions to build 'Escritor Gêmeo' board profiles and question X-rays."""

    def __init__(
        self,
        *,
        questions_repo: IQuestionRepository,
        role_router: RoleBasedLlmRouter,
        llm_gateway: ILlmJsonGatewayPort | None = None,
    ) -> None:
        self._questions = questions_repo
        self._router = role_router
        self._llm: ILlmJsonGatewayPort = llm_gateway or LlmJsonGateway()

    @staticmethod
    def list_methodologies() -> list[dict[str, Any]]:
        return [m.to_dict() for m in ITEM_WRITING_METHODOLOGIES]

    @staticmethod
    def resolve_methodologies(ids: list[str] | None) -> list[ItemWritingMethodology]:
        if not ids:
            return [m for m in ITEM_WRITING_METHODOLOGIES if m.default_enabled]
        chosen = [_METHODOLOGY_BY_ID[i] for i in ids if i in _METHODOLOGY_BY_ID]
        return chosen or [m for m in ITEM_WRITING_METHODOLOGIES if m.default_enabled]

    def list_boards_overview(self) -> list[dict[str, Any]]:
        real_qs = self._list_real_questions()
        counts: Counter[str] = Counter(_canonical_board(q.metadata.board) for q in real_qs)
        ordered_boards = list(_CURATED_BOARD_DNA.keys())
        for b in sorted(counts.keys()):
            if b and b not in ordered_boards:
                ordered_boards.append(b)
        out: list[dict[str, Any]] = []
        for b in ordered_boards:
            dna = _CURATED_BOARD_DNA.get(b)
            out.append(
                {
                    "board": b,
                    "display_name": dna.display_name if dna else b,
                    "real_question_count": counts.get(b, 0),
                    "alternative_count": dna.alternative_count if dna else 5,
                    "writing_persona": dna.writing_persona if dna else "Banca de concurso público.",
                }
            )
        return out

    def analyze_board_style(
        self,
        *,
        board: str,
        topic: str | None = None,
        discipline: str | None = None,
        use_llm: bool = False,
        max_exemplars: int = 5,
    ) -> dict[str, Any]:
        canon = _canonical_board(board)
        dna = _CURATED_BOARD_DNA.get(canon) or _CURATED_BOARD_DNA["FGV"]

        board_qs = [
            q for q in self._list_real_questions() if _canonical_board(q.metadata.board) == canon
        ]
        theme_text = " ".join(p for p in (topic, discipline) if p and p.strip()).strip()
        matched_qs = self._filter_by_theme(board_qs, theme_text) if theme_text else board_qs
        effective_pool = matched_qs if matched_qs else board_qs

        stats = self._compute_stats(effective_pool)
        exemplars = self._select_best_exemplars(effective_pool, limit=max_exemplars)

        has_theme = bool(theme_text)
        theme_match_count = len(matched_qs) if has_theme else len(board_qs)
        has_sufficient = theme_match_count >= 3
        warning: str | None = None
        if len(board_qs) == 0:
            warning = (
                f"Nenhuma questão real da banca {canon} foi encontrada no seu banco. "
                "Sem amostras reais para extrair o padrão de escrita, a geração será um "
                "'tiro no escuro' baseada apenas nas diretrizes teóricas da banca. "
                "Recomendação: importe provas reais dessa banca no Cofre de PDFs."
            )
        elif has_theme and theme_match_count == 0:
            warning = (
                f"Nenhuma questão real da banca {canon} encontrada no banco para o tema "
                f"'{theme_text}' (há {len(board_qs)} questão(ões) de outros temas). "
                "A estilometria usará o padrão geral da banca, mas a fidelidade ao tema "
                "pode ser limitada — considere importar provas da banca nessa área."
            )
        elif theme_match_count < 3:
            warning = (
                f"Apenas {theme_match_count} questão(ões) real(is) da banca {canon} encontrada(s) "
                "para este tema (ideal: ≥ 3). O 'Escritor Gêmeo' terá amostragem reduzida."
            )

        llm_profile: dict[str, Any] | None = None
        model_used: str | None = None
        if use_llm and exemplars:
            profile = self._router.resolve_profile(PipelineRole.GENERATION)
            if profile is not None:
                model_used = profile.model_id
                llm_profile = self._synthesize_twin_with_llm(
                    profile=profile,
                    board=canon,
                    theme=theme_text or "Geral",
                    stats=stats,
                    exemplars=exemplars,
                )

        return {
            "board": canon,
            "display_name": dna.display_name,
            "theme": theme_text or None,
            "total_board_questions": len(board_qs),
            "theme_match_count": theme_match_count,
            "has_sufficient_samples": has_sufficient,
            "warning": warning,
            "stats": stats,
            "writing_persona": (
                str(llm_profile.get("writing_persona"))
                if llm_profile and llm_profile.get("writing_persona")
                else dna.writing_persona
            ),
            "structural_signature": list(dna.structural_signature),
            "vocabulary_patterns": (
                list(llm_profile.get("vocabulary_patterns") or [])
                if llm_profile and llm_profile.get("vocabulary_patterns")
                else stats["frequent_commands"]
            ),
            "trap_patterns": (
                list(llm_profile.get("trap_mechanics") or [])
                if llm_profile and llm_profile.get("trap_mechanics")
                else list(dna.trap_patterns)
            ),
            "ai_twin_instructions": (
                list(llm_profile.get("distractor_playbook") or [])
                if llm_profile and llm_profile.get("distractor_playbook")
                else list(dna.ai_twin_instructions)
            ),
            "student_counter_strategy": (
                list(llm_profile.get("student_counter_strategy") or [])
                if llm_profile and llm_profile.get("student_counter_strategy")
                else list(dna.student_counter_strategy)
            ),
            "exemplars": [
                {
                    "uid": q.uid,
                    "board": q.metadata.board,
                    "year": q.metadata.year,
                    "discipline": q.discipline,
                    "statement": q.statement.raw[:500],
                    "alternatives": q.alternatives.to_dict(),
                    "answer": q.answer,
                }
                for q in exemplars
            ],
            "model_used": model_used,
        }

    def build_twin_prompt_block(
        self,
        *,
        board: str,
        topic: str,
        discipline: str | None = None,
        methodology_ids: list[str] | None = None,
    ) -> tuple[str, list[str], dict[str, Any]]:
        """Build pure 'Impressão Digital' style instructions (no raw old questions)."""
        profile_data = self.analyze_board_style(
            board=board,
            topic=topic,
            discipline=discipline,
            use_llm=False,
            max_exemplars=3,
        )
        methods = self.resolve_methodologies(methodology_ids)
        stats = profile_data["stats"]

        lines: list[str] = [
            f"=== IMPRESSÃO DIGITAL DE ESCRITA DA BANCA {profile_data['display_name']} ===",
            "REGRA DE SEPARAÇÃO ESTILO vs. CONTEÚDO: Use os parâmetros abaixo APENAS para "
            "reproduzir o ritmo de escrita, tamanho, vocabulário e armadilhas da banca. "
            f"O conteúdo técnico DEVE ser 100% sobre '{topic}' (NUNCA mude de assunto).",
            f"Persona de escrita: {profile_data['writing_persona']}",
        ]
        if stats["sample_count"] > 0:
            lines.append(
                f"Impressão digital minerada de {stats['sample_count']} questão(ões) reais: "
                f"enunciado médio ~{stats['avg_statement_words']} palavras "
                f"(~{stats['avg_sentences_per_stem']} frases); "
                f"alternativa média ~{stats['avg_alternative_words']} palavras "
                f"(razão máx/mín {stats['alt_length_ratio']}x); "
                f"estudo de caso: {stats['pct_case_study']}%; "
                f"assertivas I/II/III: {stats['pct_numbered_items']}%; "
                f"código/tabela: {stats['pct_with_code_or_table']}%."
            )
        if stats.get("opening_patterns"):
            lines.append(
                "Aberturas características da banca: " + " | ".join(stats["opening_patterns"][:5])
            )
        if stats["frequent_commands"]:
            lines.append(
                "Comandos de fechamento típicos: " + " | ".join(stats["frequent_commands"][:5])
            )

        lines.append("\nPadrões de armadilhas e indução ao erro da banca:")
        for trap in profile_data["trap_patterns"]:
            lines.append(f"- {trap}")

        lines.append("\n=== MENTALIDADE DA BANCA EXAMINADORA ===")
        lines.append(
            "- A banca NÃO quer facilitar o acerto por eliminação óbvia; ela testa domínio real."
        )
        lines.append(
            "- NUNCA crie distratores curtos, vagos ou absurdos. Um distrator só funciona se "
            "parecer plausível e próximo da alternativa correta."
        )

        lines.append("\n=== MÉTODOS DE ELABORAÇÃO SELECIONADOS ===")
        for m in methods:
            lines.append(f"- [{m.name}] {m.prompt_instruction}")

        # Deliberately pass NO raw old questions into the prompt so the LLM never leaks old topics
        return "\n".join(lines), [], profile_data

    def analyze_question_xray(
        self,
        *,
        question_uid: str | None = None,
        raw_text: str | None = None,
        board_hint: str | None = None,
    ) -> dict[str, Any]:
        """Perform a deep psychometric & board-strategy X-ray of a specific question."""
        question: ExtractedQuestion | None = None
        if question_uid and question_uid.strip():
            question = self._questions.find_by_uid(question_uid.strip())
            if question is None:
                raise ValueError(f"Questão '{question_uid}' não encontrada no banco.")

        if question is not None:
            board = _canonical_board(question.metadata.board or board_hint or "FGV")
            stem = question.statement.raw
            alts = question.alternatives.to_dict()
            answer = question.answer
            formatted = (
                f"Banca declarada: {question.metadata.board} ({question.metadata.year or 'N/A'})\n"
                f"Enunciado:\n{stem}\n\nAlternativas:\n"
                + "\n".join(f"{k}) {v}" for k, v in alts.items())
                + (f"\n\nGabarito oficial: {answer}" if answer else "")
            )
            lengths = {k: len(v) for k, v in alts.items()}
            min_len = min(lengths.values()) if lengths else 0
            max_len = max(lengths.values()) if lengths else 0
            length_ratio = round(max_len / max(min_len, 1), 2) if lengths else 1.0
        elif raw_text and raw_text.strip():
            board = _canonical_board(board_hint or "FGV")
            stem = raw_text.strip()
            alts = {}
            answer = None
            formatted = stem
            lengths = {}
            length_ratio = 1.0
        else:
            raise ValueError("Informe o ID de uma questão do banco ou cole o texto da questão.")

        dna = _CURATED_BOARD_DNA.get(board) or _CURATED_BOARD_DNA["FGV"]
        profile = self._router.resolve_profile(PipelineRole.GENERATION)
        llm_res: dict[str, Any] | None = None
        model_used: str | None = None
        if profile is not None:
            model_used = profile.model_id
            try:
                parsed = self._llm.complete_json(
                    profile=profile,
                    system_prompt=_QUESTION_XRAY_SYSTEM,
                    user_prompt=f"Analise esta questão:\n\n{formatted[:3500]}",
                    max_tokens=1400,
                    timeout_seconds=75.0,
                )
                if isinstance(parsed, dict):
                    llm_res = parsed
            except Exception as exc:
                logger.warning("LLM question X-ray failed, using heuristic fallback: %s", exc)

        alerts: list[str] = []
        if length_ratio > 1.8 and len(lengths) >= 4:
            alerts.append(
                f"Viés de tamanho detectado (razão máx/mín = {length_ratio:.2f}x): "
                "diferença acentuada entre alternativas pode entregar pista visual."
            )
        if _NEG_COMMAND_RE.search(stem):
            alerts.append("Comando negativo/exceção detectado — risco alto de inversão na leitura.")
        if llm_res and isinstance(llm_res.get("psychometric_alerts"), list):
            for a in llm_res["psychometric_alerts"]:
                txt = str(a).strip()
                if txt and txt not in alerts:
                    alerts.append(txt)

        return {
            "question_uid": question.uid if question else None,
            "board": board,
            "detected_style": (
                str(llm_res.get("detected_style"))
                if llm_res and llm_res.get("detected_style")
                else dna.display_name
            ),
            "question_format": (
                str(llm_res.get("question_format"))
                if llm_res and llm_res.get("question_format")
                else self._infer_format(stem)
            ),
            "difficulty_estimate": (
                str(llm_res.get("difficulty_estimate"))
                if llm_res and llm_res.get("difficulty_estimate")
                else "Média"
            ),
            "command_analysis": (
                str(llm_res.get("command_analysis"))
                if llm_res and llm_res.get("command_analysis")
                else dna.writing_persona
            ),
            "alternative_breakdown": (
                list(llm_res.get("alternative_breakdown") or [])
                if llm_res and isinstance(llm_res.get("alternative_breakdown"), list)
                else [
                    {
                        "letter": k,
                        "role": "Gabarito" if answer and k == answer else "Distrator",
                        "trap_type": (
                            "Gabarito oficial" if answer and k == answer else "Análise estrutural"
                        ),
                        "analysis": f"Extensão: {len(v)} caracteres.",
                    }
                    for k, v in alts.items()
                ]
            ),
            "length_ratio": length_ratio,
            "psychometric_alerts": alerts,
            "solving_strategy": (
                list(llm_res.get("solving_strategy") or [])
                if llm_res and isinstance(llm_res.get("solving_strategy"), list)
                else list(dna.student_counter_strategy)
            ),
            "model_used": model_used,
        }

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _list_real_questions(self) -> list[ExtractedQuestion]:
        return [
            q
            for q in self._questions.list_all()
            if not q.exam_uid.startswith("generated-") and len(q.statement.raw.strip()) >= 30
        ]

    @staticmethod
    def _filter_by_theme(questions: list[ExtractedQuestion], theme: str) -> list[ExtractedQuestion]:
        theme_tokens = _normalize_tokens(theme)
        if not theme_tokens:
            return questions
        scored: list[tuple[int, ExtractedQuestion]] = []
        for q in questions:
            q_text = f"{q.discipline or ''} {q.statement.raw} " + " ".join(
                q.alternatives.to_dict().values()
            )
            q_tokens = _normalize_tokens(q_text)
            hits = len(theme_tokens & q_tokens)
            if hits >= 1:
                scored.append((hits, q))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [q for _, q in scored]

    @staticmethod
    def _compute_stats(questions: list[ExtractedQuestion]) -> dict[str, Any]:
        n = len(questions)
        if n == 0:
            return {
                "sample_count": 0,
                "avg_statement_chars": 0,
                "avg_statement_words": 0,
                "avg_sentences_per_stem": 0.0,
                "avg_alternative_chars": 0,
                "avg_alternative_words": 0,
                "alt_length_ratio": 1.0,
                "pct_case_study": 0,
                "pct_numbered_items": 0,
                "pct_with_code_or_table": 0,
                "pct_with_images": 0,
                "pct_negative_command": 0,
                "opening_patterns": [],
                "frequent_commands": [],
            }

        stem_lens = [len(q.statement.raw) for q in questions]
        stem_words = [len(q.statement.raw.split()) for q in questions]
        stem_sents = [
            max(1, len([s for s in re.split(r"[.!?]+", q.statement.raw) if s.strip()]))
            for q in questions
        ]
        alt_lens: list[int] = []
        alt_words: list[int] = []
        ratios: list[float] = []
        case_cnt = 0
        items_cnt = 0
        code_cnt = 0
        img_cnt = 0
        neg_cnt = 0
        openings: Counter[str] = Counter()
        commands: Counter[str] = Counter()

        for q in questions:
            s = q.statement.raw
            words = s.split()
            if len(words) >= 3:
                opener = " ".join(words[:3]).strip(" ,:;-–")
                if len(opener) >= 8 and not opener[0].isdigit():
                    openings[opener] += 1
            if _CASE_CLUE_RE.search(s):
                case_cnt += 1
            if _ITEMS_RE.search(s):
                items_cnt += 1
            if _CODE_OR_TABLE_RE.search(s):
                code_cnt += 1
            if q.assets:
                img_cnt += 1
            if _NEG_COMMAND_RE.search(s):
                neg_cnt += 1
            for m in _COMMAND_PHRASE_RE.finditer(s):
                phrase = " ".join(m.group(0).split()).strip(" .:")
                if len(phrase) >= 12:
                    commands[phrase.lower()] += 1
            adict = q.alternatives.to_dict()
            if adict:
                lens = [len(v) for v in adict.values()]
                alt_lens.extend(lens)
                alt_words.extend(len(v.split()) for v in adict.values())
                ratios.append(max(lens) / max(min(lens), 1))

        return {
            "sample_count": n,
            "avg_statement_chars": round(sum(stem_lens) / n),
            "avg_statement_words": round(sum(stem_words) / n),
            "avg_sentences_per_stem": round(sum(stem_sents) / n, 1),
            "avg_alternative_chars": round(sum(alt_lens) / max(len(alt_lens), 1)),
            "avg_alternative_words": round(sum(alt_words) / max(len(alt_words), 1)),
            "alt_length_ratio": round(sum(ratios) / max(len(ratios), 1), 2),
            "pct_case_study": round((case_cnt / n) * 100),
            "pct_numbered_items": round((items_cnt / n) * 100),
            "pct_with_code_or_table": round((code_cnt / n) * 100),
            "pct_with_images": round((img_cnt / n) * 100),
            "pct_negative_command": round((neg_cnt / n) * 100),
            "opening_patterns": [op for op, _ in openings.most_common(5)],
            "frequent_commands": [cmd for cmd, _ in commands.most_common(6)],
        }

    @staticmethod
    def _select_best_exemplars(
        questions: list[ExtractedQuestion], limit: int
    ) -> list[ExtractedQuestion]:
        # Prefer complete questions with valid answer key and medium-to-rich statements
        ranked = sorted(
            questions,
            key=lambda q: (
                1 if q.answer else 0,
                1 if 120 <= len(q.statement.raw) <= 900 else 0,
                q.metadata.year or 0,
            ),
            reverse=True,
        )
        return ranked[:limit]

    @staticmethod
    def _infer_format(stem: str) -> str:
        if _ITEMS_RE.search(stem):
            return "Proposições Múltiplas (I, II, III / V ou F)"
        if _CODE_OR_TABLE_RE.search(stem):
            return "Análise de Código / Tabela Técnica"
        if _CASE_CLUE_RE.search(stem):
            return "Situação-Problema / Estudo de Caso"
        return "Comando Técnico Direto"

    def _synthesize_twin_with_llm(
        self,
        *,
        profile: Any,
        board: str,
        theme: str,
        stats: dict[str, Any],
        exemplars: list[ExtractedQuestion],
    ) -> dict[str, Any] | None:
        samples_text = "\n\n---\n\n".join(
            f"Enunciado: {q.statement.raw[:450]}\n"
            + "\n".join(f"{k}) {v[:180]}" for k, v in q.alternatives.to_dict().items())
            for q in exemplars[:4]
        )
        user_prompt = (
            f"Banca: {board}\nTema: {theme}\n"
            f"Métricas reais do banco: {stats}\n\n"
            f"Questões reais de amostra:\n{samples_text}"
        )
        try:
            parsed = self._llm.complete_json(
                profile=profile,
                system_prompt=_TWIN_WRITER_SYSTEM,
                user_prompt=user_prompt,
                max_tokens=1100,
                timeout_seconds=60.0,
            )
            return parsed if isinstance(parsed, dict) else None
        except Exception as exc:
            logger.warning("LLM twin-writer synthesis failed: %s", exc)
            return None
