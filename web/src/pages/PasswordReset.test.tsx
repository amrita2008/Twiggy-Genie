import { describe, expect, it } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import { errorEnvelope, json } from '../test/mockApi'
import { renderApp } from '../test/renderApp'

describe('Password reset pages', () => {
  it('links from login to forgot password and shows the generic success message', async () => {
    const { calls, user } = renderApp({
      route: '/login',
      authenticated: false,
      routes: [
        {
          method: 'POST',
          path: '/api/auth/forgot-password',
          handler: json({
            status: 'ok',
            message: 'If an account exists for this email, we have sent a password reset link.',
          }),
        },
      ],
    })
    const link = await screen.findByRole('link', { name: 'Forgot Password?' })
    expect(link).toHaveAttribute('href', '/forgot-password')
    await user.click(link)
    expect(await screen.findByRole('heading', { name: 'Forgot password' })).toBeInTheDocument()
    await user.type(screen.getByLabelText('Email'), 'tester@example.com')
    await user.click(screen.getByRole('button', { name: 'Send reset link' }))
    expect(
      await screen.findByText(
        'If an account exists for this email, we have sent a password reset link.',
      ),
    ).toBeInTheDocument()
    const call = calls.find((item) => item.pathname === '/api/auth/forgot-password')
    expect(call?.body).toEqual({ email: 'tester@example.com' })
  })

  it('shows an error when reset email delivery is not configured', async () => {
    const { user } = renderApp({
      route: '/forgot-password',
      authenticated: false,
      routes: [
        {
          method: 'POST',
          path: '/api/auth/forgot-password',
          handler: errorEnvelope(
            'EMAIL_NOT_CONFIGURED',
            'Password reset email is not configured',
            503,
          ),
        },
      ],
    })
    await screen.findByRole('heading', { name: 'Forgot password' })
    await user.type(screen.getByLabelText('Email'), 'tester@example.com')
    await user.click(screen.getByRole('button', { name: 'Send reset link' }))
    expect(await screen.findByText('Password reset email is not configured')).toBeInTheDocument()
    expect(screen.queryByText(/we have sent a password reset link/i)).not.toBeInTheDocument()
  })

  it('submits the reset token and new password, then confirms success', async () => {
    const { calls, user } = renderApp({
      route: '/reset-password?token=reset-token-123',
      authenticated: false,
      routes: [
        {
          method: 'POST',
          path: '/api/auth/reset-password',
          handler: json({ status: 'ok' }),
        },
      ],
    })
    await screen.findByRole('heading', { name: 'Reset password' })
    await user.type(screen.getByLabelText('New password'), 'brand-new-password')
    await user.type(screen.getByLabelText('Confirm new password'), 'brand-new-password')
    await user.click(screen.getByRole('button', { name: 'Reset password' }))
    expect(await screen.findByText('Your password has been reset.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Log in with your new password/i })).toHaveAttribute(
      'href',
      '/login',
    )
    const call = calls.find((item) => item.pathname === '/api/auth/reset-password')
    expect(call?.body).toEqual({
      token: 'reset-token-123',
      new_password: 'brand-new-password',
    })
  })

  it('shows invalid or expired token errors and blocks mismatched passwords', async () => {
    const { calls, user } = renderApp({
      route: '/reset-password?token=expired-token',
      authenticated: false,
      routes: [
        {
          method: 'POST',
          path: '/api/auth/reset-password',
          handler: errorEnvelope(
            'INVALID_RESET_TOKEN',
            'This password reset link is invalid or has expired.',
            400,
          ),
        },
      ],
    })
    await screen.findByRole('heading', { name: 'Reset password' })
    await user.type(screen.getByLabelText('New password'), 'brand-new-password')
    await user.type(screen.getByLabelText('Confirm new password'), 'different-password')
    await user.click(screen.getByRole('button', { name: 'Reset password' }))
    expect(await screen.findByText('The two passwords do not match.')).toBeInTheDocument()
    expect(calls.some((item) => item.pathname === '/api/auth/reset-password')).toBe(false)

    await user.clear(screen.getByLabelText('Confirm new password'))
    await user.type(screen.getByLabelText('Confirm new password'), 'brand-new-password')
    await user.click(screen.getByRole('button', { name: 'Reset password' }))
    expect(
      await screen.findByText('This password reset link is invalid or has expired.'),
    ).toBeInTheDocument()
    await waitFor(() =>
      expect(calls.some((item) => item.pathname === '/api/auth/reset-password')).toBe(true),
    )
  })
})
