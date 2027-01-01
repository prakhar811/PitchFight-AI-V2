import { render, screen } from '@testing-library/react'
import { Route, MemoryRouter, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it } from 'vitest'
import { useAuthStore } from '../stores/authStore'
import { ProtectedRoute } from './ProtectedRoute'

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/auth" element={<div>Auth screen</div>} />
        <Route element={<ProtectedRoute />}>
          <Route path="/dashboard" element={<div>Dashboard screen</div>} />
        </Route>
      </Routes>
    </MemoryRouter>,
  )
}

describe('ProtectedRoute', () => {
  beforeEach(() => {
    useAuthStore.getState().clear()
  })

  it('redirects to /auth when there is no token', () => {
    renderAt('/dashboard')
    expect(screen.getByText('Auth screen')).toBeInTheDocument()
  })

  it('renders the protected screen when a token exists', () => {
    useAuthStore.getState().setToken('a-token')
    renderAt('/dashboard')
    expect(screen.getByText('Dashboard screen')).toBeInTheDocument()
  })
})
