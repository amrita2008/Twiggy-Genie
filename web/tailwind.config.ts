import type { Config } from 'tailwindcss'

export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        berry: {
          DEFAULT: '#870044',
          dark: '#65002F',
          soft: '#F8E8EF',
        },
        wine: '#4A082B',
        magenta: '#D90050',
        coral: '#F05B48',
        cream: '#FFF8F2',
        ink: '#29232A',
        muted: '#6B626B',
        line: '#EADDE2',
        success: '#1C7C54',
        warning: '#B45309',
        danger: '#B42332',
      },
      fontFamily: {
        display: ['"Fraunces Variable"', 'Fraunces', 'Georgia', 'serif'],
        sans: ['"Plus Jakarta Sans Variable"', '"Plus Jakarta Sans"', 'system-ui', 'sans-serif'],
      },
      boxShadow: {
        card: '0 1px 2px rgba(41, 35, 42, 0.06), 0 10px 30px -18px rgba(74, 8, 43, 0.28)',
        lift: '0 18px 40px -20px rgba(74, 8, 43, 0.45)',
        focus: '0 0 0 3px rgba(217, 0, 80, 0.28)',
      },
      borderRadius: {
        xl: '0.875rem',
        '2xl': '1.125rem',
        '3xl': '1.5rem',
      },
      screens: {
        xs: '420px',
        '3xl': '1600px',
      },
    },
  },
  plugins: [],
} satisfies Config
