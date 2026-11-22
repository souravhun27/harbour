import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../lib/api";
import { ForgotPasswordPage } from "./ForgotPasswordPage";
import { ResetPasswordPage } from "./ResetPasswordPage";

describe("Password Recovery Frontend Flows", () => {
  const navigateMock = vi.fn();

  beforeEach(() => {
    vi.clearAllMocks();
    window.sessionStorage.clear();
    window.history.replaceState({}, "", "/");
  });

  describe("ForgotPasswordPage", () => {
    it("renders account recovery form elements", () => {
      render(<ForgotPasswordPage navigate={navigateMock} />);

      expect(screen.getByRole("heading", { name: /reset your/i })).toBeInTheDocument();
      expect(screen.getByRole("heading", { name: /password recovery/i })).toBeInTheDocument();
      expect(screen.getByLabelText(/email address/i)).toBeInTheDocument();
      expect(screen.getByRole("button", { name: /send instructions/i })).toBeInTheDocument();
    });

    it("validates email format before submission", async () => {
      const user = userEvent.setup();
      render(<ForgotPasswordPage navigate={navigateMock} />);

      const emailInput = screen.getByLabelText(/email address/i);
      const submitBtn = screen.getByRole("button", { name: /send instructions/i });

      await user.type(emailInput, "invalid-email");
      await user.click(submitBtn);

      expect(screen.getByText(/enter a valid email address/i)).toBeInTheDocument();
    });

    it("submits email and displays generic confirmation on success", async () => {
      const user = userEvent.setup();
      const requestResetSpy = vi.spyOn(api, "requestPasswordReset").mockResolvedValue({
        message: "If that email address is registered, instructions have been sent.",
      });

      render(<ForgotPasswordPage navigate={navigateMock} />);

      const emailInput = screen.getByLabelText(/email address/i);
      const submitBtn = screen.getByRole("button", { name: /send instructions/i });

      await user.type(emailInput, "alex@example.test");
      await user.click(submitBtn);

      await waitFor(() => {
        expect(requestResetSpy).toHaveBeenCalledWith("alex@example.test");
      });

      expect(
        screen.getByText(/if that email address is registered, password reset instructions have been sent/i),
      ).toBeInTheDocument();
    });
  });

  describe("ResetPasswordPage", () => {
    it("renders missing token error when token query parameter is absent", () => {
      window.history.replaceState({}, "", "/reset-password");
      render(<ResetPasswordPage navigate={navigateMock} />);

      expect(
        screen.getByText(/this password reset link is missing a valid security token/i),
      ).toBeInTheDocument();
    });

    it("validates password length and matching confirmation", async () => {
      window.history.replaceState({}, "", "/reset-password?token=valid-token-123456789012");
      const user = userEvent.setup();
      render(<ResetPasswordPage navigate={navigateMock} />);

      const passwordInput = screen.getByLabelText(/^new password/i);
      const confirmInput = screen.getByLabelText(/^confirm new password/i);
      const submitBtn = screen.getByRole("button", { name: /update password/i });

      // Short password
      await user.type(passwordInput, "short");
      await user.type(confirmInput, "short");
      await user.click(submitBtn);

      expect(screen.getByText(/password must be at least 12 characters long/i)).toBeInTheDocument();

      // Mismatch
      await user.clear(passwordInput);
      await user.clear(confirmInput);
      await user.type(passwordInput, "Password123456!");
      await user.type(confirmInput, "DifferentPass123!");
      await user.click(submitBtn);

      expect(screen.getByText(/passwords do not match/i)).toBeInTheDocument();
    });

    it("successfully submits matching password and redirects to login", async () => {
      window.history.replaceState({}, "", "/reset-password?token=valid-token-123456789012");
      const user = userEvent.setup();
      const resetSpy = vi.spyOn(api, "resetPassword").mockResolvedValue({
        message: "Your password has been successfully reset.",
      });

      render(<ResetPasswordPage navigate={navigateMock} />);

      const passwordInput = screen.getByLabelText(/^new password/i);
      const confirmInput = screen.getByLabelText(/^confirm new password/i);
      const submitBtn = screen.getByRole("button", { name: /update password/i });

      await user.type(passwordInput, "BrandNewPassword123!");
      await user.type(confirmInput, "BrandNewPassword123!");
      await user.click(submitBtn);

      await waitFor(() => {
        expect(resetSpy).toHaveBeenCalledWith("valid-token-123456789012", "BrandNewPassword123!");
      });

      expect(navigateMock).toHaveBeenCalledWith("/login?reset=success", true);
    });
  });
});
