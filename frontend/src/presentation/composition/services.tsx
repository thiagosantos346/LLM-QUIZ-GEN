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
  ImportExamPdfMockUseCase,
  LlmGatewayFactory,
  ManageProviderProfilesUseCase,
  QuestionQualityAuditChain,
  RunMockExamSessionUseCase,
} from "@/application";
import type { IQuestionRepository, ISyllabusRepository } from "@/domain";
import {
  FakePdfExtractor,
  FakeQuestionGeneratorGateway,
  InMemoryExamQuestionRepository,
  InMemoryProviderConfigRepository,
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
}

/** Composition root: the only place that wires infrastructure into use cases. */
export function createServices(options: { latencyMs?: number } = {}): AppServices {
  const latency = options.latencyMs;
  const questions = new InMemoryExamQuestionRepository(undefined, { latencyMs: latency });
  const syllabus = new InMemorySyllabusRepository(undefined, latency ?? 80);
  const providers = new ManageProviderProfilesUseCase(
    new InMemoryProviderConfigRepository(undefined, { latencyMs: latency })
  );
  const fake = new FakeQuestionGeneratorGateway({ latencyMs: latency });
  const gateway = new ActiveProfileGateway(new LlmGatewayFactory(() => fake), () => providers.getActive());
  const styles = new ExamBoardStyleRegistry();
  const audit = new AuditQuestionQualityUseCase(QuestionQualityAuditChain.default(gateway), questions, gateway);
  return {
    questions,
    syllabus,
    styles,
    providers,
    filter: new FilterQuestionsByPyramidUseCase(questions, syllabus),
    generate: new GenerateStyledQuestionsUseCase(gateway, questions, syllabus, styles),
    audit,
    approve: new ApproveGeneratedQuestionUseCase(audit, questions),
    importPdf: new ImportExamPdfMockUseCase(new FakePdfExtractor(latency ?? 300), questions),
    buildExam: new BuildMockExamUseCase(questions, syllabus),
    exam: new RunMockExamSessionUseCase(questions, gateway),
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
