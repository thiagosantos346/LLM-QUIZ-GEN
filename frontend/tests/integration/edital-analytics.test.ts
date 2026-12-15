// SPDX-License-Identifier: AGPL-3.0-only

import { beforeEach, describe, expect, it } from "vitest";
import {
  BuildMockExamUseCase,
  GetPerformanceAnalyticsUseCase,
  ListPublicNoticesUseCase,
  RecordExamAttemptUseCase,
  RegisterPublicNoticeUseCase,
  RunMockExamSessionUseCase,
  SyllabusExtractorService,
} from "@/application";
import { ExamSessionConfig } from "@/domain";
import {
  FakeQuestionGeneratorGateway,
  InMemoryExamAttemptRepository,
  InMemoryExamQuestionRepository,
  InMemoryPublicNoticeRepository,
  InMemorySyllabusRepository,
} from "@/infrastructure";
import { SEED_JUSTIFICATIONS, SYLLABUS_TREE, seedQuestions } from "../fixtures/seed";
import { TCE_GO_TI_RAW_TEXT, seedExamAttempts, seedPublicNotices } from "../fixtures/tceGoTiNotice";

const fast = { latencyMs: 0 };
let noticesRepo: InMemoryPublicNoticeRepository;
let attemptsRepo: InMemoryExamAttemptRepository;
let questionsRepo: InMemoryExamQuestionRepository;
let syllabusRepo: InMemorySyllabusRepository;
let gateway: FakeQuestionGeneratorGateway;

beforeEach(() => {
  noticesRepo = new InMemoryPublicNoticeRepository(seedPublicNotices(), fast);
  attemptsRepo = new InMemoryExamAttemptRepository(seedExamAttempts(), fast);
  questionsRepo = new InMemoryExamQuestionRepository(seedQuestions(), fast);
  syllabusRepo = new InMemorySyllabusRepository(SYLLABUS_TREE, 0);
  gateway = new FakeQuestionGeneratorGateway({ latencyMs: 0, justifications: SEED_JUSTIFICATIONS });
});

describe("SyllabusExtractorService — TCE GO - TI", () => {
  it("extracts all 11 blocks and granular subtopics from the official TCE GO - TI text", () => {
    const nodes = new SyllabusExtractorService().extract(TCE_GO_TI_RAW_TEXT, "tce-ti");
    expect(nodes).toHaveLength(11);
    expect(nodes.map((n) => n.title)).toEqual([
      "Engenharia de Software",
      "Desenvolvimento de Sistemas",
      "Engenharia de Software Assistida por Inteligência Artificial e Sistemas Agentivos",
      "DevOps, Plataforma de Desenvolvimento e Engenharia de Entrega",
      "Banco de Dados",
      "Inteligência Artificial, Ciência de Dados e Automação",
      "Segurança da Informação",
      "Sistemas Operacionais, Redes e Computação em Nuvem",
      "Governança de Tecnologia da Informação",
      "Legislação Aplicada à Tecnologia da Informação",
      "Língua Inglesa (Leitura Técnica)",
    ]);
    const dev = nodes[1]!;
    expect(dev.children.some((c) => c.title.includes("Node.js"))).toBe(true);
    expect(dev.children.some((c) => c.title.includes("OAuth 2.0"))).toBe(true);
    const gov = nodes[8]!;
    expect(gov.children.some((c) => c.title.includes("14.133/2021"))).toBe(true);
  });

  it("joins mid-sentence wrapped lowercase lines without breaking subtopics", () => {
    const wrapped = [
      "Noções de Controle Externo",
      "Técnicas e procedimentos de auditoria: exame",
      "documental, inspeção física, conferência de cálculos; processo",
      "de controle externo, contraditório e ampla defesa.",
    ].join("\n");
    const nodes = new SyllabusExtractorService().extract(wrapped, "tce-adm");
    expect(nodes).toHaveLength(1);
    expect(nodes[0]?.children.map((c) => c.title)).toEqual([
      "Técnicas e procedimentos de auditoria: exame documental, inspeção física, conferência de cálculos",
      "processo de controle externo, contraditório e ampla defesa",
    ]);
  });

  it("never breaks parenthetical enumerations or mid-phrase wraps like TCE GO - GERAL", () => {
    const raw = [
      "Língua Portuguesa",
      "Compreensão e interpretação de textos de gêneros",
      "variados. Sinonímia e",
      "antonímia. Redação",
      "(confronto e reconhecimento de frases corretas e incorretas; organização e reorganização de orações e períodos; equivalência e",
      "transformação de estruturas).",
    ].join("\n");
    const nodes = new SyllabusExtractorService().extract(raw, "tce-geral");
    expect(nodes).toHaveLength(1);
    expect(nodes[0]?.children.map((c) => c.title)).toEqual([
      "Compreensão e interpretação de textos de gêneros variados",
      "Sinonímia e antonímia",
      "Redação (confronto e reconhecimento de frases corretas e incorretas; organização e reorganização de orações e períodos; equivalência e transformação de estruturas)",
    ]);
  });
});

describe("RegisterPublicNoticeUseCase & ListPublicNoticesUseCase", () => {
  it("seeds TCE GO - TI and registers a new public notice from raw text", async () => {
    const listUc = new ListPublicNoticesUseCase(noticesRepo);
    expect((await listUc.list()).map((n) => n.title)).toContain("TCE GO - TI");

    const registerUc = new RegisterPublicNoticeUseCase(noticesRepo);
    const created = await registerUc.execute({
      title: "CGU - Auditoria",
      rawText: "Auditoria Governamental\nNormas de auditoria; planejamento e execução.",
    });

    expect(created.extractedNodes).toHaveLength(1);
    expect(created.extractedNodes[0]?.children).toHaveLength(2);
    expect((await listUc.findById(created.id))?.title).toBe("CGU - Auditoria");
  });
});

describe("RecordExamAttemptUseCase & GetPerformanceAnalyticsUseCase", () => {
  it("computes overall KPIs, topic breakdown, attempt history and cognitive traps from seed + new attempt", async () => {
    const analyticsUc = new GetPerformanceAnalyticsUseCase(attemptsRepo);
    const initial = await analyticsUc.execute("edital-tce-go-ti");
    expect(initial.totalExams).toBe(2);
    expect(initial.totalQuestions).toBe(7); // 4 + 3
    expect(initial.totalCorrect).toBe(4); // 2 + 2
    expect(initial.averageAccuracy).toBe(57); // Math.round(4/7 * 100)
    expect(initial.averageSecondsPerQuestion).toBe(137); // Math.round((540+420)/7)
    // Weakest topic first
    expect(initial.topicPerformance[0]?.accuracyPercentage).toBe(0);
    expect(initial.cognitiveTrapRanking.length).toBeGreaterThan(0);

    // Run a new exam linked to TCE GO - TI and record it
    const session = await new RunMockExamSessionUseCase(questionsRepo, gateway).start({
      questionIds: ["ti-db-postgres-1", "ti-gov-cobit-1"],
      durationSeconds: 300,
    });
    session.answer("ti-db-postgres-1", "C"); // correct
    session.answer("ti-gov-cobit-1", "C"); // wrong: Inversão de exceção legal
    const result = session.finish();

    const recordUc = new RecordExamAttemptUseCase(attemptsRepo);
    const recorded = await recordUc.execute({
      session,
      result,
      editalId: "edital-tce-go-ti",
      editalTitle: "TCE GO - TI",
      elapsedSeconds: 100,
    });

    expect(recorded.accuracyPercentage).toBe(50);
    const updated = await analyticsUc.execute("edital-tce-go-ti");
    expect(updated.totalExams).toBe(3);
    expect(updated.totalQuestions).toBe(9);
    expect(updated.totalCorrect).toBe(5);
    expect(updated.cognitiveTrapRanking[0]).toEqual({
      cognitiveError: "Inversão de exceção legal",
      count: 2,
    });
  });

  it("maps bank questions to a PublicNotice tree in BuildMockExamUseCase", async () => {
    const builder = new BuildMockExamUseCase(questionsRepo, syllabusRepo);
    const notice = (await noticesRepo.findById("edital-tce-go-ti"))!;
    const counts = await builder.topicCounts({}, notice.extractedNodes);
    expect(counts.get("tce-ti-banco-de-dados")).toBeGreaterThanOrEqual(1);
    const plan = await builder.execute(
      ExamSessionConfig.create({
        questionCount: 5,
        feedbackMode: "end_of_exam",
        selectedTopicIds: ["tce-ti-banco-de-dados"],
      }),
      notice.extractedNodes
    );
    expect(plan.questions.some((q) => q.id === "ti-db-postgres-1")).toBe(true);
  });
});
