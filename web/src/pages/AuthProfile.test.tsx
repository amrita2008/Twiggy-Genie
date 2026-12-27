import { describe, expect, it } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import { errorEnvelope, json } from '../test/mockApi'
import {
  EMPTY_CART,
  TEST_PROFILE,
  TEST_USER,
  renderApp,
} from '../test/renderApp'

describe('Authentication and protected routes', () => {
  it('redirects a guest from a protected route to login', async () => {
    renderApp({ route: '/orders', authenticated: false })
    expect(await screen.findByRole('heading', { name: 'Log in' })).toBeInTheDocument()
    expect(screen.getByText(/Use the account you created for Twiggy Genie/)).toBeInTheDocument()
  })

  it('logs in through the session endpoint and returns to the requested page', async () => {
    const { calls, user } = renderApp({
      route: '/login?next=/orders',
      authenticated: false,
      routes: [
        { method: 'POST', path: '/api/auth/login', handler: json(TEST_USER) },
        { method: 'GET', path: '/api/profile', handler: json(TEST_PROFILE) },
        { method: 'GET', path: '/api/cart', handler: json(EMPTY_CART) },
        { method: 'GET', path: '/api/orders', handler: json([]) },
      ],
    })

    await screen.findByRole('heading', { name: 'Log in' })
    await user.type(screen.getByLabelText('Email'), 'tester@example.com')
    await user.type(screen.getByLabelText('Password'), 'correct horse battery')
    await user.click(screen.getByRole('button', { name: /Log in/i }))

    expect(await screen.findByRole('heading', { name: 'Your order history' })).toBeInTheDocument()
    const loginCall = calls.find((call) => call.method === 'POST' && call.pathname === '/api/auth/login')
    expect(loginCall?.body).toEqual({ email: 'tester@example.com', password: 'correct horse battery' })
    expect(sessionStorage.length).toBe(0)
    expect(localStorage.length).toBe(0)
  })

  it('shows a clear message for rejected login credentials', async () => {
    const { calls, user } = renderApp({
      route: '/login',
      authenticated: false,
      routes: [
        {
          method: 'POST',
          path: '/api/auth/login',
          handler: errorEnvelope('UNAUTHENTICATED', 'Invalid credentials', 401),
        },
      ],
    })
    await screen.findByRole('heading', { name: 'Log in' })
    await user.type(screen.getByLabelText('Email'), 'wrong@example.com')
    await user.type(screen.getByLabelText('Password'), 'bad password')
    await user.click(screen.getByRole('button', { name: /Log in/i }))
    expect(await screen.findByText('Email or password is not correct.')).toBeInTheDocument()
    expect(calls.filter((call) => call.pathname === '/api/auth/login').length).toBe(1)
    expect(screen.getByRole('heading', { name: 'Log in' })).toBeInTheDocument()
  })

  it('signs up with the real profile fields including explicit allergen list', async () => {
    const createdProfile = {
      ...TEST_PROFILE,
      user_id: '22222222-2222-2222-2222-222222222222',
      address: null,
      allergens: ['peanut'],
      default_budget_inr: 750,
    }
    const { calls, user } = renderApp({
      route: '/signup?next=/',
      authenticated: false,
      routes: [
        {
          method: 'POST',
          path: '/api/auth/signup',
          handler: json({
            user_id: createdProfile.user_id,
            email: 'new@example.com',
            profile: createdProfile,
          }),
        },
        { method: 'GET', path: '/api/cart', handler: json(EMPTY_CART) },
        {
          method: 'GET',
          path: /^\/api\/restaurants\?limit=12$/,
          handler: json({
            results: [],
            hidden_for_safety: 0,
            hidden_unverified: 0,
            applied_profile: { diet: 'veg', allergens: ['peanut'] },
          }),
        },
      ],
    })

    await screen.findByRole('heading', { name: 'Create your account' })
    await user.type(screen.getByLabelText('Email'), 'new@example.com')
    await user.type(screen.getByLabelText('Password'), 'strongpass123')
    await user.type(screen.getByLabelText('Confirm password'), 'strongpass123')
    await user.click(screen.getByRole('checkbox', { name: 'Peanut' }))
    const budget = screen.getByLabelText('Default budget (₹)')
    await user.clear(budget)
    await user.type(budget, '750')
    await user.click(screen.getByRole('button', { name: 'Create account' }))

    expect(await screen.findByRole('heading', { name: /Good food\./i })).toBeInTheDocument()
    const signupCall = calls.find((call) => call.method === 'POST' && call.pathname === '/api/auth/signup')
    expect(signupCall?.body).toEqual({
      email: 'new@example.com',
      password: 'strongpass123',
      profile: {
        address: null,
        city: 'Bengaluru',
        diet: 'veg',
        allergens: ['peanut'],
        default_budget_inr: 750,
      },
    })
  })

  it('clears the session and redirects to login when the API returns 401', async () => {
    renderApp({
      route: '/orders',
      routes: [
        {
          method: 'GET',
          path: '/api/orders',
          handler: errorEnvelope('UNAUTHENTICATED', 'Session expired', 401),
        },
      ],
    })
    expect(await screen.findByRole('heading', { name: 'Log in' })).toBeInTheDocument()
  })
})

describe('ProfilePage', () => {
  it('sends only changed fields and preserves an explicit empty allergen list', async () => {
    const updated = {
      ...TEST_PROFILE,
      diet: 'vegan' as const,
      allergens: [],
      default_budget_inr: 900,
    }
    const { calls, user } = renderApp({
      route: '/profile',
      routes: [
        {
          method: 'PUT',
          path: '/api/profile',
          handler: json(updated),
        },
      ],
    })

    await screen.findByRole('heading', { name: 'Your food preferences' })
    const saveButton = screen.getByRole('button', { name: 'Save changes' })
    expect(saveButton).toBeDisabled()
    expect(screen.getByLabelText('Delivery address')).toHaveValue('12 Berry Lane')
    expect(screen.getByLabelText('City')).toHaveValue('Bengaluru')
    expect(screen.getByLabelText('Diet')).toHaveValue('veg')
    expect(screen.getByRole('checkbox', { name: 'Peanut' })).toBeChecked()

    await user.selectOptions(screen.getByLabelText('Diet'), 'vegan')
    await user.click(screen.getByRole('checkbox', { name: 'Peanut' }))
    const budget = screen.getByLabelText('Default budget (₹)')
    await user.clear(budget)
    await user.type(budget, '900')
    expect(screen.getByText('You have unsaved changes.')).toBeInTheDocument()
    await user.click(saveButton)

    expect(await screen.findByText('Your profile is saved.')).toBeInTheDocument()
    const putCall = calls.find((call) => call.method === 'PUT' && call.pathname === '/api/profile')
    expect(putCall?.body).toEqual({
      diet: 'vegan',
      allergens: [],
      default_budget_inr: 900,
    })
  })

  it('shows backend profile validation errors without pretending to save', async () => {
    const { user } = renderApp({
      route: '/profile',
      routes: [
        {
          method: 'PUT',
          path: '/api/profile',
          handler: errorEnvelope('VALIDATION_ERROR', 'Budget is out of range', 400),
        },
      ],
    })
    await screen.findByRole('heading', { name: 'Your food preferences' })
    const budget = screen.getByLabelText('Default budget (₹)')
    await user.clear(budget)
    await user.type(budget, '1000')
    await user.click(screen.getByRole('button', { name: 'Save changes' }))
    expect(await screen.findByText('Budget is out of range')).toBeInTheDocument()
    expect(screen.queryByText('Your profile is saved.')).not.toBeInTheDocument()
  })

  it('logs out through the backend and clears the session', async () => {
    const { calls, user } = renderApp({ route: '/profile' })
    await screen.findByRole('heading', { name: 'Your food preferences' })
    await user.click(screen.getByRole('button', { name: /Log out/i }))
    expect(await screen.findByRole('heading', { name: 'Log in' })).toBeInTheDocument()
    await waitFor(() =>
      expect(calls.some((call) => call.method === 'POST' && call.pathname === '/api/auth/logout')).toBe(true),
    )
  })

  it('exposes food preferences from Settings with saved values prepopulated', async () => {
    const updated = { ...TEST_PROFILE, allergens: ['peanut', 'dairy'], default_budget_inr: 600 }
    const { calls, user } = renderApp({
      route: '/settings',
      routes: [{ method: 'PUT', path: '/api/profile', handler: json(updated) }],
    })
    expect(await screen.findByText('Settings')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Food Preferences' })).toBeInTheDocument()
    expect(screen.getByLabelText('Diet')).toHaveValue('veg')
    expect(screen.getByRole('checkbox', { name: 'Peanut' })).toBeChecked()
    expect(screen.getByLabelText('Default budget (₹)')).toHaveValue(500)

    await user.click(screen.getByRole('checkbox', { name: 'Dairy' }))
    const budget = screen.getByLabelText('Default budget (₹)')
    await user.clear(budget)
    await user.type(budget, '600')
    await user.click(screen.getByRole('button', { name: 'Save changes' }))
    expect(await screen.findByText('Your profile is saved.')).toBeInTheDocument()
    const putCall = calls.find((call) => call.method === 'PUT' && call.pathname === '/api/profile')
    expect(putCall?.body).toEqual({ allergens: ['peanut', 'dairy'], default_budget_inr: 600 })
  })
})
