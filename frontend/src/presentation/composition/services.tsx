// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { createContext, useContext, type ReactNode } from "react";
import {
  ActiveProfileGateway,
  ApproveGeneratedQuestionUseCase,
  AuditQuestionQualityUseCase,
  BuildMockExamUseCase,
  ExamBoardStyleRegistry,
  FilterQuestionsByPyramidUseCase,
  GenerateStyledQuestionsUseCase,
  GetPerformanceAnalyticsUseCase,
  ImportExamPdfMockUseCase,
  ListPublicNoticesUseCase,
  LlmGatewayFactory,
  ManageProviderProfilesUseCase,
  QuestionQualityAuditChain,
  RecordExamAttemptUseCase,
  RegisterPublicNoticeUseCase,
  RunMockExamSessionUseCase,
  SyllabusExtractorService,
} from "@/application";
import type { IQuestionRepository, ISyllabusRepository } from "@/domain";
import {
  FakePdfExtractor,
  FakeQuestionGeneratorGateway,
  HttpExamQuestionRepository,
  HttpPdfExtractor,
  HttpProviderConfigRepository,
  HttpQuestionGeneratorGateway,
  HttpRagCuratorGateway,
  InMemoryExamAttemptRepository,
  InMemoryExamQuestionRepository,
  InMemoryProviderConfigRepository,
  InMemoryPublicNoticeRepository,
  InMemorySyllabusRepository,
} from "@/infrastructure";

export interface AppServices {
  readonly questions: IQuestionRepository;
  readonly syllabus: ISyllabusRepository;
  readonly styles: ExamBoardStyleRegistry;
  readonly providers: ManageProviderProfilesUseCase;
  readonly filter: FilterQuestionsByPyramidUseCase;
  readonly generate: GenerateStyledQuestionsUseCase;
  readonly audit: AuditQuestionQualityUseCase;
  readonly approve: ApproveGeneratedQuestionUseCase;
  readonly importPdf: ImportExamPdfMockUseCase;
  readonly buildExam: BuildMockExamUseCase;
  readonly exam: RunMockExamSessionUseCase;
  readonly extractor: SyllabusExtractorService;
  readonly notices: ListPublicNoticesUseCase;
  readonly registerNotice: RegisterPublicNoticeUseCase;
  readonly recordAttempt: RecordExamAttemptUseCase;
  readonly analytics: GetPerformanceAnalyticsUseCase;
  readonly ragCurator: HttpRagCuratorGateway;
}

/** Composition root: the only place that wires infrastructure into use cases. */
export function createServices(options: { latencyMs?: number; persist?: boolean; useHttp?: boolean } = {}): AppServices {
  const latency = options.latencyMs;
  const persist = options.persist ?? (typeof options.latencyMs === "undefined");
  const useHttp = options.useHttp ?? (typeof options.latencyMs === "undefined");
  const inMemoryQuestions = new InMemoryExamQuestionRepository(undefined, { latencyMs: latency });
  const questions: IQuestionRepository = useHttp
    ? new HttpExamQuestionRepository({ fallback: inMemoryQuestions })
    : inMemoryQuestions;
  const syllabus = new InMemorySyllabusRepository(undefined, latency ?? 80);
  const inMemoryProviders = new InMemoryProviderConfigRepository(undefined, { latencyMs: latency });
  const providers = new ManageProviderProfilesUseCase(
    useHttp ? new HttpProviderConfigRepository({ fallback: inMemoryProviders }) : inMemoryProviders
  );
  const noticesRepo = new InMemoryPublicNoticeRepository(undefined, { latencyMs: latency, persist });
  const attemptsRepo = new InMemoryExamAttemptRepository(undefined, { latencyMs: latency, persist });
  const fake = new FakeQuestionGeneratorGateway({ latencyMs: latency });
  const httpGen = new HttpQuestionGeneratorGateway({ fallback: fake });
  const gateway = new ActiveProfileGateway(
    new LlmGatewayFactory(() => (useHttp ? httpGen : fake)),
    () => providers.getActive()
  );
  const styles = new ExamBoardStyleRegistry();
  const audit = new AuditQuestionQualityUseCase(QuestionQualityAuditChain.default(gateway), questions, gateway);
  const extractor = new SyllabusExtractorService();
  return {
    questions,
    syllabus,
    styles,
    providers,
    filter: new FilterQuestionsByPyramidUseCase(questions, syllabus),
    generate: new GenerateStyledQuestionsUseCase(gateway, questions, syllabus, styles),
    audit,
    approve: new ApproveGeneratedQuestionUseCase(audit, questions),
    importPdf: new ImportExamPdfMockUseCase(
      useHttp ? new HttpPdfExtractor() : new FakePdfExtractor(latency ?? 300),
      questions
    ),
    buildExam: new BuildMockExamUseCase(questions, syllabus),
    exam: new RunMockExamSessionUseCase(questions, gateway),
    extractor,
    notices: new ListPublicNoticesUseCase(noticesRepo),
    registerNotice: new RegisterPublicNoticeUseCase(noticesRepo, extractor),
    recordAttempt: new RecordExamAttemptUseCase(attemptsRepo),
    analytics: new GetPerformanceAnalyticsUseCase(attemptsRepo),
    ragCurator: new HttpRagCuratorGateway(),
  };
}

const ServicesContext = createContext<AppServices | null>(null);

export function ServicesProvider({ services, children }: { services: AppServices; children: ReactNode }) {
  return <ServicesContext.Provider value={services}>{children}</ServicesContext.Provider>;
}

export function useServices(): AppServices {
  const s = useContext(ServicesContext);
  if (!s) throw new Error("useServices must be used within ServicesProvider.");
  return s;
}
