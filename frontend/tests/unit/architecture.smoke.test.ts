// SPDX-License-Identifier: AGPL-3.0-only

import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { RegisterQuestionUseCase } from "@/application";
import type { Question } from "@/domain";
import { InMemoryQuestionRepository } from "@/infrastructure";
import { BootstrapBanner } from "@/presentation";

describe("Architecture & Environment Smoke Test", () => {
  it("resolves @/ aliases across Clean Architecture layers", async () => {
    const repository = new InMemoryQuestionRepository();
    const useCase = new RegisterQuestionUseCase(repository);

    const sampleQuestion: Question = {
      id: "q-smoke-1",
      examTarget: "TCE-GO",
      boardName: "FCC",
      discipline: "Controle Externo",
      topic: "Competências Constitucionais",
      format: "multiple_choice",
      statement: "Assinale a alternativa correta sobre o controle externo.",
      alternatives: [
        { id: "a", label: "A", text: "Alternativa correta", isCorrect: true },
        { id: "b", label: "B", text: "Alternativa incorreta", isCorrect: false },
      ],
      rationale: "Fundamentação baseada na Constituição Estadual.",
    };

    await useCase.execute(sampleQuestion);
    const saved = await repository.findById("q-smoke-1");

    expect(saved).not.toBeNull();
    expect(saved?.examTarget).toBe("TCE-GO");
  });

  it("renders presentation components in jsdom", () => {
    render(React.createElement(BootstrapBanner, { examTarget: "TCE-GO" }));

    expect(
      screen.getByRole("heading", { name: /Engenharia de Questões e Simulados/i })
    ).toBeInTheDocument();
    expect(screen.getByText(/TCE-GO/i)).toBeInTheDocument();
  });
});
