// SPDX-License-Identifier: AGPL-3.0-only

import React from "react";
import { render, screen } from "@testing-library/react";
import { defineFeature, loadFeature } from "jest-cucumber";
import { expect } from "vitest";
import { RegisterQuestionUseCase } from "@/application";
import type { Question } from "@/domain";
import { InMemoryQuestionRepository } from "@/infrastructure";
import { BootstrapBanner } from "@/presentation";

const feature = loadFeature("./tests/bdd/bootstrap.feature");

defineFeature(feature, (test) => {
  test("Registro de questão e renderização inicial do banner", ({
    given,
    when,
    then,
  }) => {
    let repository: InMemoryQuestionRepository;
    let useCase: RegisterQuestionUseCase;
    let registeredId: string;

    given(
      "que o repositório em memória e o caso de uso de registro estão configurados",
      () => {
        repository = new InMemoryQuestionRepository();
        useCase = new RegisterQuestionUseCase(repository);
      }
    );

    when(
      /^registro uma questão válida para o certame "([^"]*)" e renderizo o banner inicial$/,
      async (examTarget: string) => {
        const question: Question = {
          id: "q-bdd-1",
          examTarget,
          boardName: "Cebraspe",
          discipline: "Direito Administrativo",
          topic: "Atos Administrativos",
          format: "true_false",
          statement: "O ato administrativo goza de presunção relativa de legitimidade.",
          alternatives: [
            { id: "c", label: "Certo", text: "Certo", isCorrect: true },
            { id: "e", label: "Errado", text: "Errado", isCorrect: false },
          ],
          rationale: "Presunção juris tantum conforme doutrina majoritária.",
        };

        const saved = await useCase.execute(question);
        registeredId = saved.id;
        render(React.createElement(BootstrapBanner, { examTarget }));
      }
    );

    then(
      /^a questão deve ser persistida no repositório e o certame "([^"]*)" deve estar visível na tela$/,
      async (examTarget: string) => {
        const persisted = await repository.findById(registeredId);
        expect(persisted).not.toBeNull();
        expect(persisted?.examTarget).toBe(examTarget);
        expect(screen.getByText(examTarget)).toBeInTheDocument();
      }
    );
  });
});
