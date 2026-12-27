import type { Config } from 'tailwindcss'

export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        berry: {
          DEFAULT: '#722F43',
          dark: '#481D2C',
          soft: '#DDB7B4',
        },
        wine: '#481D2C',
        magenta: '#722F43',
        coral: '#B87983',
        cream: '#F7F1E8',
        ink: '#292321',
        muted: '#76665F',
        line: '#EDE2D3',
        success: '#287A50',
        warning: '#B87983',
        danger: '#D62828',
        lime: {
          DEFAULT: '#DDB7B4',
          soft: '#F7F1E8',
        },
        citrus: '#EDE2D3',
        mist: '#EDE2D3',
        charcoal: '#292321',
        rose: {
          muted: '#B87983',
          soft: '#DDB7B4',
        },
        burgundy: {
          DEFAULT: '#722F43',
          deep: '#481D2C',
        },
      },
      fontFamily: {
        display: ['"Fraunces Variable"', 'Fraunces', 'Georgia', 'serif'],
        sans: ['"Plus Jakarta Sans Variable"', 'Plus Jakarta Sans', 'system-ui', 'sans-serif'],
      },
      boxShadow: {
        card: '0 1px 2px rgba(41, 35, 33, 0.06), 0 12px 34px -22px rgba(114, 47, 67, 0.15)',
        lift: '0 24px 52px -28px rgba(114, 47, 67, 0.25)',
        focus: '0 0 0 4px rgba(114, 47, 67, 0.18)',
        glow: '0 0 0 1px rgba(221, 183, 180, 0.45), 0 18px 44px -24px rgba(114, 47, 67, 0.2)',
      },
      borderRadius: {
        xl: '0.875rem',
        '2xl': '1.125rem',
        '3xl': '1.5rem',
        '4xl': '2rem',
      },
      screens: {
        xs: '420px',
        '3xl': '1600px',
      },
    },
  },
  plugins: [],
} satisfies Config
