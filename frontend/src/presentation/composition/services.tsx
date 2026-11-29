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
import type {
  ExamAttemptRecord,
  ExamQuestion,
  IExamAttemptRepository,
  IPublicNoticeRepository,
  IQuestionRepository,
  ISyllabusRepository,
  LlmProviderProfile,
  PublicNotice,
  SyllabusNode,
} from "@/domain";
import {
  FakePdfExtractor,
  FakeQuestionGeneratorGateway,
  HttpBatchExtractor,
  HttpExamAttemptRepository,
  HttpExamQuestionRepository,
  HttpPdfExtractor,
  HttpProviderConfigRepository,
  HttpPublicNoticeRepository,
  HttpQuestionGeneratorGateway,
  HttpRagCuratorGateway,
  InMemoryExamAttemptRepository,
  InMemoryExamQuestionRepository,
  InMemoryProviderConfigRepository,
  InMemoryPublicNoticeRepository,
  InMemorySyllabusRepository,
  type BatchIngestionReportDto,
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
  readonly batchExtract: (files: readonly File[]) => Promise<BatchIngestionReportDto>;
  readonly buildExam: BuildMockExamUseCase;
  readonly exam: RunMockExamSessionUseCase;
  readonly extractor: SyllabusExtractorService;
  readonly notices: ListPublicNoticesUseCase;
  readonly registerNotice: RegisterPublicNoticeUseCase;
  readonly recordAttempt: RecordExamAttemptUseCase;
  readonly analytics: GetPerformanceAnalyticsUseCase;
  readonly ragCurator: HttpRagCuratorGateway;
  readonly isBackendOffline: () => boolean;
}

export interface CreateServicesOptions {
  readonly latencyMs?: number;
  readonly persist?: boolean;
  readonly useHttp?: boolean;
  readonly seedQuestions?: readonly ExamQuestion[];
  readonly seedSyllabus?: readonly SyllabusNode[];
  readonly seedNotices?: readonly PublicNotice[];
  readonly seedAttempts?: readonly ExamAttemptRecord[];
  readonly seedProfiles?: readonly LlmProviderProfile[];
  readonly fakeGateway?: FakeQuestionGeneratorGateway;
}

/** Composition root: wires real HTTP repositories in production, or explicit fixtures in tests. */
export function createServices(options: CreateServicesOptions = {}): AppServices {
  const latency = options.latencyMs ?? 0;
  const persist = options.persist ?? false;
  const useHttp = options.useHttp ?? (typeof options.latencyMs === "undefined" && !options.seedQuestions);

  const inMemoryQuestions = new InMemoryExamQuestionRepository(options.seedQuestions ?? [], {
    latencyMs: latency,
  });
  const httpQuestions = useHttp ? new HttpExamQuestionRepository({ fallback: inMemoryQuestions }) : null;
  const questions: IQuestionRepository = httpQuestions ?? inMemoryQuestions;

  const syllabus = new InMemorySyllabusRepository(options.seedSyllabus ?? [], latency);
  const inMemoryProviders = new InMemoryProviderConfigRepository(options.seedProfiles ?? [], {
    latencyMs: latency,
  });
  const providers = new ManageProviderProfilesUseCase(
    useHttp ? new HttpProviderConfigRepository({ fallback: inMemoryProviders }) : inMemoryProviders
  );

  const httpNotices = useHttp ? new HttpPublicNoticeRepository() : null;
  const noticesRepo: IPublicNoticeRepository =
    httpNotices ?? new InMemoryPublicNoticeRepository(options.seedNotices ?? [], { latencyMs: latency, persist });

  const attemptsRepo: IExamAttemptRepository = useHttp
    ? new HttpExamAttemptRepository()
    : new InMemoryExamAttemptRepository(options.seedAttempts ?? [], { latencyMs: latency, persist });

  const fake = options.fakeGateway ?? new FakeQuestionGeneratorGateway({ latencyMs: latency });
  const httpGen = new HttpQuestionGeneratorGateway({ fallback: fake });
  const gateway = new ActiveProfileGateway(
    new LlmGatewayFactory(() => (useHttp ? httpGen : fake)),
    () => providers.getActive()
  );

  const styles = new ExamBoardStyleRegistry();
  const audit = new AuditQuestionQualityUseCase(QuestionQualityAuditChain.default(gateway), questions, gateway);
  const extractor = new SyllabusExtractorService();
  const batchHttp = new HttpBatchExtractor();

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
      useHttp ? new HttpPdfExtractor() : new FakePdfExtractor(latency),
      questions
    ),
    batchExtract: async (files: readonly File[]) => {
      if (useHttp) return batchHttp.extractBatch(files);
      const fakePdf = new FakePdfExtractor(latency);
      const matched: Array<BatchIngestionReportDto["matched_pairs"][number]> = [];
      for (const f of files) {
        const extracted = await fakePdf.extract(f.name, () => undefined);
        for (const q of extracted) await questions.save(q);
        matched.push({
          exam_filename: f.name,
          answer_key_filename: "gabarito-auto.pdf",
          exam_uid: `batch-${f.name}`,
          question_count: extracted.length,
          annulled_count: 0,
          match_score: 7.0,
        });
      }
      return {
        matched_pairs: matched,
        unmatched_exams: [],
        unmatched_answer_keys: [],
        knowledge_materials: [],
      };
    },
    buildExam: new BuildMockExamUseCase(questions, syllabus),
    exam: new RunMockExamSessionUseCase(questions, gateway),
    extractor,
    notices: new ListPublicNoticesUseCase(noticesRepo),
    registerNotice: new RegisterPublicNoticeUseCase(noticesRepo, extractor),
    recordAttempt: new RecordExamAttemptUseCase(attemptsRepo),
    analytics: new GetPerformanceAnalyticsUseCase(attemptsRepo),
    ragCurator: new HttpRagCuratorGateway(),
    isBackendOffline: () => Boolean(httpQuestions?.isOffline || httpNotices?.isOffline),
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
