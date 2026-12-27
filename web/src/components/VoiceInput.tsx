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

const SILENCE_TIMEOUT_MS = 10000

export function VoiceInput({ onTranscript, disabled = false }: VoiceInputProps) {
  const [state, setState] = useState<VoiceState>('idle')
  const [transcript, setTranscript] = useState('')
  const [interim, setInterim] = useState('')
  const recognitionRef = useRef<SpeechRecognition | null>(null)
  const isSupportedRef = useRef(false)
  const transcriptRef = useRef('')
  const silenceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const submittedRef = useRef(false)
  const stateRef = useRef<VoiceState>('idle')
  const submitFnRef = useRef<(() => void) | null>(null)
  const onTranscriptRef = useRef(onTranscript)

  // Keep refs in sync
  useEffect(() => {
    stateRef.current = state
  }, [state])

  useEffect(() => {
    onTranscriptRef.current = onTranscript
  }, [onTranscript])

  const clearSilenceTimer = useCallback(() => {
    if (silenceTimerRef.current) {
      clearTimeout(silenceTimerRef.current)
      silenceTimerRef.current = null
    }
  }, [])

  const submitTranscript = useCallback(() => {
    if (submittedRef.current) return
    submittedRef.current = true
    stateRef.current = 'idle'

    clearSilenceTimer()

    try {
      recognitionRef.current?.stop()
    } catch {
      // ignore
    }

    const text = transcriptRef.current.trim()
    if (text) {
      onTranscriptRef.current(text)
    }

    transcriptRef.current = ''
    setTranscript('')
    setInterim('')
    setState('idle')
  }, [clearSilenceTimer])

  // Keep submitFnRef in sync
  useEffect(() => {
    submitFnRef.current = submitTranscript
  }, [submitTranscript])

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
    recognition.continuous = true
    recognition.interimResults = true
    recognition.lang = 'en-IN'

    recognition.onresult = (event: SpeechRecognitionEvent) => {
      if (submittedRef.current) return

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
        transcriptRef.current = (transcriptRef.current + ' ' + finalText.trim()).trim()
        setTranscript(transcriptRef.current)
      }
      setInterim(interimText.trim())

      // Reset silence timer on speech
      clearSilenceTimer()
      if (stateRef.current === 'listening' && !submittedRef.current) {
        silenceTimerRef.current = setTimeout(() => {
          submitFnRef.current?.()
        }, SILENCE_TIMEOUT_MS)
      }
    }

    recognition.onerror = (event: SpeechRecognitionErrorEvent) => {
      if (event.error === 'aborted') return
      if (event.error === 'no-speech') {
        return
      }
      if (submittedRef.current) return
      setState('error')
      if (event.error === 'audio-capture') {
        setTranscript('Microphone permission denied. Check browser settings.')
      } else if (event.error === 'not-allowed') {
        setTranscript('Microphone permission denied. Check browser settings.')
      } else {
        setTranscript(`Speech recognition error: ${event.error}`)
      }
    }

    recognition.onend = () => {
      // If we're still in listening state (unexpected end), restart
      if (stateRef.current === 'listening' && !submittedRef.current) {
        try {
          recognition.start()
        } catch {
          // Already started or error
        }
      }
    }

    recognitionRef.current = recognition

    return () => {
      clearSilenceTimer()
      try {
        recognition.abort()
      } catch {
        // ignore
      }
      recognitionRef.current = null
    }
  }, [clearSilenceTimer])

  const startListening = useCallback(() => {
    if (disabled || state === 'unsupported' || state === 'listening') return
    setState('listening')
    setTranscript('')
    setInterim('')
    transcriptRef.current = ''
    submittedRef.current = false
    stateRef.current = 'listening'

    try {
      recognitionRef.current?.start()
    } catch {
      // Already started
    }

    clearSilenceTimer()
    silenceTimerRef.current = setTimeout(() => {
      submitFnRef.current?.()
    }, SILENCE_TIMEOUT_MS)
  }, [disabled, state, clearSilenceTimer])

  const stopListening = useCallback(() => {
    if (state !== 'listening' || submittedRef.current) return
    submitTranscript()
  }, [state, submitTranscript])

  const cancelListening = useCallback(() => {
    submittedRef.current = true
    stateRef.current = 'idle'
    clearSilenceTimer()
    try {
      recognitionRef.current?.abort()
    } catch {
      // ignore
    }
    transcriptRef.current = ''
    setTranscript('')
    setInterim('')
    setState('idle')
    submittedRef.current = false
  }, [clearSilenceTimer])

  if (state === 'unsupported') {
    return (
      <span className="text-xs text-muted italic">
        Voice input not supported in this browser
      </span>
    )
  }

  const displayText = transcript || interim

  return (
    <div className="flex items-center gap-2">
      {state === 'listening' && (
        <div className="flex flex-1 min-w-0 items-center gap-2">
          <span className="relative flex h-2 w-2 shrink-0">
            <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-magenta opacity-75" />
            <span className="relative inline-flex h-2 w-2 rounded-full bg-magenta" />
          </span>
          <p className="text-xs text-muted truncate">
            {displayText || 'Listening...'}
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
            ? 'bg-magenta text-white border-magenta animate-pulse'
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