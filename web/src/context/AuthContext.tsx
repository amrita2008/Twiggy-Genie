import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { ApiError, authApi, profileApi, setUnauthorizedHandler } from '../lib/api'
import type { Profile, ProfileUpdate, SignupInput, User } from '../types/api'

type AuthStatus = 'loading' | 'authenticated' | 'guest'

interface AuthContextValue {
  status: AuthStatus
  user: User | null
  profile: Profile | null
  login: (email: string, password: string) => Promise<void>
  signup: (input: SignupInput) => Promise<void>
  logout: () => Promise<void>
  updateProfile: (patch: ProfileUpdate) => Promise<Profile>
  refreshProfile: () => Promise<void>
  clearSession: () => void
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>('loading')
  const [user, setUser] = useState<User | null>(null)
  const [profile, setProfile] = useState<Profile | null>(null)

  const clearSession = useCallback(() => {
    setUser(null)
    setProfile(null)
    setStatus('guest')
  }, [])

  useEffect(() => {
    setUnauthorizedHandler(clearSession)
    return () => setUnauthorizedHandler(null)
  }, [clearSession])

  useEffect(() => {
    const controller = new AbortController()
    async function restore() {
      try {
        const me = await authApi.me(controller.signal)
        const currentProfile = await profileApi.get(controller.signal)
        setUser(me)
        setProfile(currentProfile)
        setStatus('authenticated')
      } catch (error) {
        if (error instanceof DOMException && error.name === 'AbortError') return
        if (error instanceof ApiError && error.status === 401) clearSession()
        else clearSession()
      }
    }
    void restore()
    return () => controller.abort()
  }, [clearSession])

  const login = useCallback(async (email: string, password: string) => {
    const me = await authApi.login(email, password)
    const currentProfile = await profileApi.get()
    setUser(me)
    setProfile(currentProfile)
    setStatus('authenticated')
  }, [])

  const signup = useCallback(async (input: SignupInput) => {
    const result = await authApi.signup(input)
    setUser({ user_id: result.user_id, email: result.email })
    setProfile(result.profile)
    setStatus('authenticated')
  }, [])

  const logout = useCallback(async () => {
    try {
      await authApi.logout()
    } catch {
      // The local session is cleared even if the server token was already gone.
    }
    clearSession()
  }, [clearSession])

  const updateProfile = useCallback(async (patch: ProfileUpdate) => {
    const updated = await profileApi.update(patch)
    setProfile(updated)
    return updated
  }, [])

  const refreshProfile = useCallback(async () => {
    const updated = await profileApi.get()
    setProfile(updated)
  }, [])

  const value = useMemo<AuthContextValue>(
    () => ({
      status,
      user,
      profile,
      login,
      signup,
      logout,
      updateProfile,
      refreshProfile,
      clearSession,
    }),
    [
      status,
      user,
      profile,
      login,
      signup,
      logout,
      updateProfile,
      refreshProfile,
      clearSession,
    ],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext)
  if (!context) throw new Error('useAuth must be used inside AuthProvider')
  return context
}
