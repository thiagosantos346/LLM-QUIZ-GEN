// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { createContext, useContext, type ReactNode } from "react";
import {
  ActiveProfileGateway,
  ApproveGeneratedQuestionUseCase,
  AuditQuestionQualityUseCase,
  BuildMockExamUseCase,
  ClearQuestionBankUseCase,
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
  checkBackendHealthDetailed,
  FakePdfExtractor,
  FakeQuestionGeneratorGateway,
  HttpBatchExtractor,
  HttpDocumentVaultGateway,
  HttpExamAttemptRepository,
  HttpExamQuestionRepository,
  HttpIntelligenceGateway,
  HttpLocalLlmGateway,
  HttpPdfExtractor,
  HttpProviderConfigRepository,
  HttpPublicNoticeRepository,
  HttpQuestionGeneratorGateway,
  HttpRagCuratorGateway,
  InMemoryDocumentVaultGateway,
  InMemoryExamAttemptRepository,
  InMemoryExamQuestionRepository,
  InMemoryLocalLlmGateway,
  InMemoryProviderConfigRepository,
  InMemoryPublicNoticeRepository,
  InMemorySyllabusRepository,
  type BatchIngestionReportDto,
  type BatchJobStatusDto,
  type HealthProbeResult,
  type IDocumentVaultGateway,
  type IIntelligenceGateway,
  type ILocalLlmGateway,
  type ManualPairResponseDto,
  type OrphanKeyDto,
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
  readonly batchExtract: (
    files: readonly File[],
    onProgress?: (job: BatchJobStatusDto) => void
  ) => Promise<BatchIngestionReportDto>;
  readonly listOrphanKeys: () => Promise<OrphanKeyDto[]>;
  readonly pairManual: (payload: {
    exam_uid: string;
    answer_key_file_id?: string;
    answer_key_text?: string;
  }) => Promise<ManualPairResponseDto>;
  readonly buildExam: BuildMockExamUseCase;
  readonly clearBank: ClearQuestionBankUseCase;
  readonly exam: RunMockExamSessionUseCase;
  readonly extractor: SyllabusExtractorService;
  readonly notices: ListPublicNoticesUseCase;
  readonly registerNotice: RegisterPublicNoticeUseCase;
  readonly recordAttempt: RecordExamAttemptUseCase;
  readonly analytics: GetPerformanceAnalyticsUseCase;
  readonly ragCurator: HttpRagCuratorGateway;
  readonly localLlm: ILocalLlmGateway;
  readonly vault: IDocumentVaultGateway;
  readonly intelligence: IIntelligenceGateway;
  readonly isBackendOffline: () => boolean;
  readonly getBackendApiError?: () => string | null;
  readonly probeBackendHealth?: () => Promise<HealthProbeResult>;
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
  const vault: IDocumentVaultGateway = useHttp
    ? new HttpDocumentVaultGateway()
    : new InMemoryDocumentVaultGateway();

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
    batchExtract: async (
      files: readonly File[],
      onProgress?: (job: BatchJobStatusDto) => void
    ) => {
      if (useHttp) {
        const failedFiles: Array<{ filename: string; reason: string }> = [];
        const uploaded = await vault.uploadDocuments(files, {
          concurrency: 4,
          retries: 2,
          onProgress: (p) => {
            onProgress?.({
              job_id: "vault-pool",
              status: p.completed >= p.total ? "completed" : "running",
              total_files: p.total,
              processed_files: p.completed,
              current_file: p.currentFile,
              current_step: "Catalogando no Cofre de PDFs (pool HTTP)",
              progress_percent: p.percent,
              report: null,
              error: null,
            });
          },
          onFileError: (f) => failedFiles.push(f),
        });
        return {
          matched_pairs: [],
          unmatched_exams: uploaded
            .filter((d) => d.detected_kind === "EXAM")
            .map((d) => ({ exam_filename: d.filename, exam_uid: d.id, question_count: 0 })),
          unmatched_answer_keys: uploaded
            .filter((d) => d.detected_kind === "ANSWER_KEY")
            .map((d) => ({ answer_key_filename: d.filename, entry_count: 0, file_id: d.id })),
          knowledge_materials: uploaded
            .filter((d) => d.detected_kind === "UNKNOWN")
            .map((d) => ({ filename: d.filename, source_id: d.id })),
          failed_files: failedFiles,
        };
      }
      const fakePdf = new FakePdfExtractor(latency);
      const matched: Array<BatchIngestionReportDto["matched_pairs"][number]> = [];
      for (let i = 0; i < files.length; i += 1) {
        const f = files[i]!;
        onProgress?.({
          job_id: "local-batch",
          status: "running",
          total_files: files.length,
          processed_files: i,
          current_file: f.name,
          current_step: "extracting",
          progress_percent: Math.round((i / Math.max(files.length, 1)) * 100),
          report: null,
          error: null,
        });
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
      const report: BatchIngestionReportDto = {
        matched_pairs: matched,
        unmatched_exams: [],
        unmatched_answer_keys: [],
        knowledge_materials: [],
        failed_files: [],
      };
      onProgress?.({
        job_id: "local-batch",
        status: "completed",
        total_files: files.length,
        processed_files: files.length,
        current_file: files[files.length - 1]?.name ?? "",
        current_step: "done",
        progress_percent: 100,
        report,
        error: null,
      });
      return report;
    },
    listOrphanKeys: () => (useHttp ? batchHttp.listOrphanKeys() : Promise.resolve([])),
    pairManual: (payload) =>
      useHttp
        ? batchHttp.pairManual(payload)
        : Promise.resolve({ exam_uid: payload.exam_uid, updated_count: 0 }),
    buildExam: new BuildMockExamUseCase(questions, syllabus),
    clearBank: new ClearQuestionBankUseCase(questions),
    exam: new RunMockExamSessionUseCase(questions, gateway),
    extractor,
    notices: new ListPublicNoticesUseCase(noticesRepo),
    registerNotice: new RegisterPublicNoticeUseCase(noticesRepo, extractor),
    recordAttempt: new RecordExamAttemptUseCase(attemptsRepo),
    analytics: new GetPerformanceAnalyticsUseCase(attemptsRepo),
    ragCurator: new HttpRagCuratorGateway(),
    localLlm: useHttp ? new HttpLocalLlmGateway() : new InMemoryLocalLlmGateway(),
    vault,
    intelligence: new HttpIntelligenceGateway(useHttp ? undefined : ""),
    isBackendOffline: () => Boolean(httpQuestions?.isOffline || httpNotices?.isOffline),
    getBackendApiError: () => httpQuestions?.lastApiError ?? httpNotices?.lastApiError ?? null,
    probeBackendHealth: useHttp ? () => checkBackendHealthDetailed() : undefined,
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
