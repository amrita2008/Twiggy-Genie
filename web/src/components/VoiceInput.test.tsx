import { describe, expect, it, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, fireEvent, act } from '@testing-library/react'
import { VoiceInput } from './VoiceInput'

let mockRecognitionInstance: any = null // eslint-disable-line @typescript-eslint/no-explicit-any

beforeEach(() => {
  mockRecognitionInstance = null
  const MockSR = vi.fn().mockImplementation(() => {
    const instance = {
      continuous: false,
      interimResults: false,
      lang: '',
      start: vi.fn(),
      stop: vi.fn(),
      abort: vi.fn(),
      onresult: null,
      onerror: null,
      onend: null,
    }
    mockRecognitionInstance = instance
    return instance
  })
  window.SpeechRecognition = MockSR
  // @ts-expect-error window type
  window.webkitSpeechRecognition = undefined
})

afterEach(() => {
  vi.useRealTimers()
})


describe('VoiceInput', () => {
  it('shows unsupported message when SpeechRecognition is not available', () => {
    // @ts-expect-error window type
    delete window.SpeechRecognition
    // @ts-expect-error window type
    delete window.webkitSpeechRecognition
    render(<VoiceInput onTranscript={vi.fn()} />)
    expect(screen.getByText(/Voice input not supported/i)).toBeInTheDocument()
  })

  it('renders microphone button when supported', () => {
    render(<VoiceInput onTranscript={vi.fn()} />)
    expect(screen.getByRole('button', { name: /Start voice input/i })).toBeInTheDocument()
  })

  it('starts listening on button click', async () => {
    const onTranscript = vi.fn()
    render(<VoiceInput onTranscript={onTranscript} />)
    const button = screen.getByRole('button', { name: /Start voice input/i })
    fireEvent.click(button)
    expect(mockRecognitionInstance.start).toHaveBeenCalled()
  })

  it('does not start listening when disabled', () => {
    render(<VoiceInput onTranscript={vi.fn()} disabled />)
    const button = screen.getByRole('button', { name: /Start voice input/i })
    expect(button).toBeDisabled()
  })

  it('shows listening state with animated indicator', async () => {
    const onTranscript = vi.fn()
    render(<VoiceInput onTranscript={onTranscript} />)
    const button = screen.getByRole('button', { name: /Start voice input/i })
    fireEvent.click(button)
    expect(screen.getByRole('button', { name: /Stop listening/i })).toBeInTheDocument()
  })

  it('submits transcript after 10 seconds of silence', async () => {
    vi.useFakeTimers()
    const onTranscript = vi.fn()
    render(<VoiceInput onTranscript={onTranscript} />)
    const button = screen.getByRole('button', { name: /Start voice input/i })
    fireEvent.click(button)

    act(() => {
      if (mockRecognitionInstance.onresult) {
        const event = {
          resultIndex: 0,
          results: [{ isFinal: true, 0: { transcript: 'hello world' } }],
        }
        mockRecognitionInstance.onresult(event)
      }
    })

    act(() => {
      vi.advanceTimersByTime(10000)
    })

    expect(onTranscript).toHaveBeenCalledWith('hello world')
  })

  it('submits immediately on manual stop', async () => {
    const onTranscript = vi.fn()
    render(<VoiceInput onTranscript={onTranscript} />)
    const button = screen.getByRole('button', { name: /Start voice input/i })
    fireEvent.click(button)

    act(() => {
      if (mockRecognitionInstance.onresult) {
        const event = {
          resultIndex: 0,
          results: [{ isFinal: true, 0: { transcript: 'stop test' } }],
        }
        mockRecognitionInstance.onresult(event)
      }
    })

    const stopButton = screen.getByRole('button', { name: /Stop listening/i })
    fireEvent.click(stopButton)

    expect(onTranscript).toHaveBeenCalledWith('stop test')
  })

  it('prevents duplicate submission', async () => {
    vi.useFakeTimers()
    const onTranscript = vi.fn()
    render(<VoiceInput onTranscript={onTranscript} />)
    const button = screen.getByRole('button', { name: /Start voice input/i })
    fireEvent.click(button)

    act(() => {
      if (mockRecognitionInstance.onresult) {
        const event = {
          resultIndex: 0,
          results: [{ isFinal: true, 0: { transcript: 'duplicate test' } }],
        }
        mockRecognitionInstance.onresult(event)
      }
    })

    act(() => {
      vi.advanceTimersByTime(10000)
    })

    expect(onTranscript).toHaveBeenCalledTimes(1)
  })

  it('handles empty transcript gracefully', async () => {
    vi.useFakeTimers()
    const onTranscript = vi.fn()
    render(<VoiceInput onTranscript={onTranscript} />)
    const button = screen.getByRole('button', { name: /Start voice input/i })
    fireEvent.click(button)

    act(() => {
      vi.advanceTimersByTime(10000)
    })

    expect(onTranscript).not.toHaveBeenCalled()
  })

  it('handles error states gracefully', async () => {
    const onTranscript = vi.fn()
    render(<VoiceInput onTranscript={onTranscript} />)
    const button = screen.getByRole('button', { name: /Start voice input/i })
    fireEvent.click(button)

    act(() => {
      if (mockRecognitionInstance.onerror) {
        mockRecognitionInstance.onerror({ error: 'not-allowed' })
      }
    })

    expect(screen.getByText(/Microphone permission denied/i)).toBeInTheDocument()
  })
})
