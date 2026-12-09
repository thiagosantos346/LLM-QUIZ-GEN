// SPDX-License-Identifier: AGPL-3.0-only

import { beforeEach, describe, expect, it } from "vitest";
import {
  ApproveGeneratedQuestionUseCase,
  AuditQuestionQualityUseCase,
  BuildMockExamUseCase,
  QuestionQualityAuditChain,
  RunMockExamSessionUseCase,
  SyllabusTextMatcherService,
} from "@/application";
import { ExamSessionConfig } from "@/domain";
import {
  FakeQuestionGeneratorGateway,
  InMemoryExamQuestionRepository,
  InMemorySyllabusRepository,
} from "@/infrastructure";
import { SEED_JUSTIFICATIONS, SYLLABUS_TREE, seedQuestions } from "../fixtures/seed";

const fast = { latencyMs: 0 };
let questions: InMemoryExamQuestionRepository;
let syllabus: InMemorySyllabusRepository;
let gateway: FakeQuestionGeneratorGateway;

beforeEach(() => {
  questions = new InMemoryExamQuestionRepository(seedQuestions(), fast);
  syllabus = new InMemorySyllabusRepository(SYLLABUS_TREE, 0);
  gateway = new FakeQuestionGeneratorGateway({ latencyMs: 0, justifications: SEED_JUSTIFICATIONS });
});

describe("SyllabusTextMatcherService", () => {
  it("matches pasted syllabus lines ignoring accents, numbering and case", () => {
    const matcher = new SyllabusTextMatcherService();
    const res = matcher.match(
      "1. Controle externo e tribunais de contas;\n2. Licitacoes e contratos (Lei 14.133);\n3. Blockchain quântico",
      SYLLABUS_TREE
    );
    expect(res.matchedTopicIds).toEqual(expect.arrayContaining(["cf-ce", "da-lic"]));
    expect(res.coverage).toBeCloseTo(2 / 3);
    expect(res.unmatchedItems).toEqual(["Blockchain quântico"]);
  });
});

describe("BuildMockExamUseCase", () => {
  it("counts available questions per topic without double counting parents", async () => {
    const builder = new BuildMockExamUseCase(questions, syllabus);
    const counts = await builder.topicCounts({ sourceFilter: "real_only" });
    expect(counts.get("da")).toBe(2); // fgv-2024-da-1, cebraspe-2023-da-1 (not gen-seed-1, no double count)
    expect(counts.get("pt-int")).toBe(1);
  });

  it("caps questionCount at availableCount and supports sourceFilter", async () => {
    const builder = new BuildMockExamUseCase(questions, syllabus, undefined, () => 0.5);
    const plan = await builder.execute(
      ExamSessionConfig.create({
        questionCount: 50,
        feedbackMode: "end_of_exam",
        sourceFilter: "real_only",
        selectedTopicIds: ["da"],
      })
    );
    expect(plan.availableCount).toBe(2);
    expect(plan.questions).toHaveLength(2);
    expect(plan.questions.every((q) => q.origin === "real")).toBe(true);
  });

  it("builds an exam from raw syllabus text and reports coverage", async () => {
    const builder = new BuildMockExamUseCase(questions, syllabus);
    const plan = await builder.execute(
      ExamSessionConfig.create({
        questionCount: 5,
        feedbackMode: "immediate",
        rawSyllabusText: "Atos Administrativos\nMatemática Financeira",
      })
    );
    expect(plan.coverage).toBe(1);
    expect(plan.matchedTopicIds).toEqual(expect.arrayContaining(["da-atos", "rl-fin"]));
    expect(plan.questions.length).toBeGreaterThanOrEqual(3);
  });
});

describe("ApproveGeneratedQuestionUseCase", () => {
  it("approves clean generated items and blocks flawed ones", async () => {
    const audit = new AuditQuestionQualityUseCase(QuestionQualityAuditChain.default(gateway), questions, gateway);
    const approve = new ApproveGeneratedQuestionUseCase(audit, questions);

    const approved = await approve.execute("gen-seed-1");
    expect(approved.status).toBe("approved");
    await expect(approve.execute("gen-seed-2")).rejects.toThrow(/failed the quality audit/);
  });
});

describe("RunMockExamSessionUseCase feedback strategies", () => {
  it("hides answer key until finish() in end_of_exam mode and allows changing answers", async () => {
    const session = await new RunMockExamSessionUseCase(questions, gateway).start({
      questionIds: ["fgv-2023-rl-3"],
      durationSeconds: 120,
      feedbackMode: "end_of_exam",
    });

    session.answer("fgv-2023-rl-3", "A");
    expect(session.getFeedback("fgv-2023-rl-3")).toBeNull();
    session.answer("fgv-2023-rl-3", "C");
    expect(session.getFeedback("fgv-2023-rl-3")).toBeNull();

    const result = session.finish();
    expect(result.score).toBe(1);
    expect(session.getFeedback("fgv-2023-rl-3")?.isCorrect).toBe(true);
    expect(result.topicStats).toEqual(
      expect.arrayContaining([{ topicId: "rl-prob", total: 1, correct: 1 }])
    );
  });

  it("reveals feedback immediately after confirmAnswer() in immediate mode and locks answer", async () => {
    const session = await new RunMockExamSessionUseCase(questions, gateway).start({
      questionIds: ["fgv-2023-rl-3"],
      durationSeconds: 120,
      feedbackMode: "immediate",
    });

    session.answer("fgv-2023-rl-3", "A");
    expect(session.getFeedback("fgv-2023-rl-3")).toBeNull();

    const fb = session.confirmAnswer("fgv-2023-rl-3");
    expect(fb).not.toBeNull();
    expect(fb?.isCorrect).toBe(false);
    expect(fb?.correct).toBe("C");
    expect(fb?.diagnosis?.cognitiveError).toBe("Produto simples");
    expect(() => session.answer("fgv-2023-rl-3", "C")).toThrow(/already confirmed/);
  });

  it("supports pausing and resuming the timer", async () => {
    let now = 0;
    const session = await new RunMockExamSessionUseCase(questions, gateway, () => now).start({
      questionIds: ["fcc-2023-rl-1"],
      durationSeconds: 60,
    });
    now = 10_000;
    session.pause();
    now = 40_000;
    expect(session.remainingSeconds()).toBe(50);
    session.resume();
    now = 50_000;
    expect(session.remainingSeconds()).toBe(40);
  });
});

describe("SyllabusTextMatcherService.matchQuestion precision", () => {
  it("does not match PNRS waste-management 'ciclo de vida dos produtos' to 'ciclo de vida de software'", async () => {
    const { SyllabusTextMatcherService } = await import("@/application");
    const { SyllabusNode } = await import("@/domain");

    const tree = [
      new SyllabusNode({
        id: "eng-sw",
        title: "Engenharia de Software",
        children: [
          new SyllabusNode({ id: "eng-sw-1", title: "ciclo de vida de software" }),
          new SyllabusNode({ id: "eng-sw-2", title: "Scrum e Kanban" }),
        ],
      }),
    ];
    const matcher = new SyllabusTextMatcherService();

    const pnrs =
      "A coleta seletiva é um dos instrumentos da Política Nacional de Resíduos Sólidos (PNRS), " +
      "juntamente com os sistemas de logística reversa e implementação da responsabilidade " +
      "compartilhada pelo ciclo de vida dos produtos.";
    expect(matcher.matchQuestion(pnrs, tree)).toEqual([]);

    const realSw =
      "No ciclo de vida de software iterativo e incremental, o framework Scrum organiza entregas em sprints.";
    expect(matcher.matchQuestion(realSw, tree)).toEqual(
      expect.arrayContaining(["eng-sw-1", "eng-sw-2"])
    );

    const legisTree = [
      new SyllabusNode({
        id: "legis-inst",
        title: "Legislação Institucional",
        children: [
          new SyllabusNode({ id: "legis-20", title: "Informação" }),
          new SyllabusNode({ id: "legis-8", title: "Regimento" }),
        ],
      }),
    ];
    const sanQuestion =
      "Uma SAN Fibre Channel (SAN FC) usa o protocolo Fibre Channel para transportar informações de status.";
    const soapQuestion =
      "O protocolo SOAP é uma especificação da W3C para troca de informações estruturadas em XML.";
    expect(matcher.matchQuestion(sanQuestion, legisTree)).toEqual([]);
    expect(matcher.matchQuestion(soapQuestion, legisTree)).toEqual([]);
  });

  it("deduplicates identical questions imported across multiple exams, preferring known board", async () => {
    const { AlternativeSet, ExamQuestion, ExamSessionConfig } = await import("@/domain");
    const { InMemoryExamQuestionRepository } = await import("@/infrastructure");
    const alts = AlternativeSet.create([
      { letter: "A", text: "Opção A" },
      { letter: "B", text: "Opção B" },
    ]);
    const stmt =
      "Ao compulsar a Lei nº 5.810/1994 do Estado do Pará, que dispõe sobre o Regime Jurídico Único dos Servidores Públicos Civis.";
    const q1 = ExamQuestion.create({
      id: "exam-a0128c19-q16",
      board: "Desconhecida",
      year: 2024,
      organ: "SEFA",
      role: "Cargo 1",
      discipline: "Direito Administrativo",
      topicIds: ["dir-adm"],
      statement: stmt,
      alternatives: alts,
      answer: "A",
      status: "extracted",
      origin: "real",
    });
    const q2 = ExamQuestion.create({
      id: "exam-a38cc3cb-q16",
      board: "FGV",
      year: 2024,
      organ: "SEFA",
      role: "Cargo 2",
      discipline: "Direito Administrativo",
      topicIds: ["dir-adm"],
      statement: stmt,
      alternatives: alts,
      answer: "A",
      status: "reviewed",
      origin: "real",
    });
    const repo = new InMemoryExamQuestionRepository([q1, q2]);
    const builder = new BuildMockExamUseCase(repo, syllabus);
    const plan = await builder.execute(
      ExamSessionConfig.create({ questionCount: 5, feedbackMode: "end_of_exam" })
    );
    expect(plan.questions).toHaveLength(1);
    expect(plan.questions[0]!.id).toBe("exam-a38cc3cb-q16");
  });
});
