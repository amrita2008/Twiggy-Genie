import { useState, useRef, useEffect, useCallback } from 'react'

export interface VoiceInputProps {
  onTranscript: (text: string) => void
  disabled?: boolean
}

type VoiceState = 'idle' | 'listening' | 'error' | 'unsupported'

interface SpeechRecognitionEvent {
  resultIndex: number
  results: SpeechRecognitionResultList
}

interface SpeechRecognitionErrorEvent {
  error: string
}

interface SpeechRecognition extends EventTarget {
  continuous: boolean
  interimResults: boolean
  lang: string
  start(): void
  stop(): void
  abort(): void
  onresult: ((event: SpeechRecognitionEvent) => void) | null
  onerror: ((event: SpeechRecognitionErrorEvent) => void) | null
  onend: (() => void) | null
}

declare global {
  interface Window {
    SpeechRecognition: new () => SpeechRecognition
    webkitSpeechRecognition: new () => SpeechRecognition
  }
}

export function VoiceInput({ onTranscript, disabled = false }: VoiceInputProps) {
  const [state, setState] = useState<VoiceState>('idle')
  const [transcript, setTranscript] = useState('')
  const recognitionRef = useRef<SpeechRecognition | null>(null)
  const isSupportedRef = useRef(false)

  useEffect(() => {
    const supported =
      typeof window !== 'undefined' &&
      ('webkitSpeechRecognition' in window || 'SpeechRecognition' in window)

    isSupportedRef.current = supported

    if (!supported) {
      setState('unsupported')
      return
    }

    const RecognitionClass =
      window.SpeechRecognition || window.webkitSpeechRecognition
    const recognition = new RecognitionClass()
    recognition.continuous = false
    recognition.interimResults = true
    recognition.lang = 'en-IN'

    recognition.onresult = (event: SpeechRecognitionEvent) => {
      let finalText = ''
      let interimText = ''

      for (let i = event.resultIndex; i < event.results.length; ++i) {
        const result = event.results[i]
        if (result.isFinal) {
          finalText += result[0].transcript
        } else {
          interimText += result[0].transcript
        }
      }

      if (finalText.trim()) {
        setTranscript(finalText)
      } else if (interimText.trim()) {
        setTranscript(interimText)
      }
    }

    recognition.onerror = (event: SpeechRecognitionErrorEvent) => {
      if (event.error === 'aborted') return
      setState('error')
      if (event.error === 'no-speech') {
        setTranscript('No speech detected. Try again.')
      } else if (event.error === 'audio-capture') {
        setTranscript('Microphone permission denied. Check browser settings.')
      } else if (event.error === 'not-allowed') {
        setTranscript('Microphone permission denied. Check browser settings.')
      } else {
        setTranscript(`Speech recognition error: ${event.error}`)
      }
    }

    recognition.onend = () => {
      if (state === 'listening') {
        setState('idle')
      }
    }

    recognitionRef.current = recognition
  }, [state])

  const startListening = useCallback(() => {
    if (disabled || state === 'unsupported') return
    setState('listening')
    setTranscript('')
    try {
      recognitionRef.current?.start()
    } catch {
      // Already started
    }
  }, [disabled, state])

  const stopListening = useCallback(() => {
    recognitionRef.current?.stop()
    if (transcript.trim()) {
      onTranscript(transcript.trim())
      setTranscript('')
      setState('idle')
    } else {
      setState('idle')
      setTranscript('')
    }
  }, [transcript, onTranscript])

  const cancelListening = useCallback(() => {
    recognitionRef.current?.abort()
    setState('idle')
    setTranscript('')
  }, [])

  if (state === 'unsupported') {
    return (
      <span className="text-xs text-muted italic">
        Voice input not supported in this browser
      </span>
    )
  }

  return (
    <div className="flex items-center gap-2">
      {state === 'listening' && (
        <div className="flex-1 min-w-0">
          <p className="text-xs text-muted truncate">
            {transcript || 'Listening...'}
          </p>
        </div>
      )}
      {state === 'error' && (
        <div className="flex-1 min-w-0">
          <p className="text-xs text-danger truncate">{transcript}</p>
        </div>
      )}
      <button
        type="button"
        onClick={state === 'listening' ? stopListening : startListening}
        disabled={disabled}
        className={`inline-flex h-10 w-10 items-center justify-center rounded-lg border transition ${
          state === 'listening'
            ? 'bg-magenta text-white border-magenta'
            : 'bg-white text-berry border-berry/15 hover:bg-berry-soft'
        }`}
        aria-label={state === 'listening' ? 'Stop listening' : 'Start voice input'}
        aria-pressed={state === 'listening'}
        title={state === 'listening' ? 'Stop' : 'Speak'}
      >
        {state === 'listening' ? '⏹' : '🎤'}
      </button>
      {state === 'listening' && (
        <button
          type="button"
          onClick={cancelListening}
          className="inline-flex h-10 w-10 items-center justify-center rounded-lg border border-line bg-white text-muted hover:bg-rose-50 hover:text-danger"
          aria-label="Cancel"
          title="Cancel"
        >
          ✕
        </button>
      )}
    </div>
  )
}