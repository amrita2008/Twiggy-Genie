const CUISINE_IMAGES: Record<string, string> = {
  'South Indian': '/images/south-indian.jpg',
  'North Indian': '/images/north-indian.jpg',
  Biryani: '/images/biryani.jpg',
  Chinese: '/images/chinese.jpg',
  'Street Food': '/images/street-food.jpg',
  Healthy: '/images/healthy.jpg',
  Seafood: '/images/seafood.jpg',
  Desserts: '/images/desserts.jpg',
}

const DISH_KEYWORDS: Array<[RegExp, string]> = [
  [/dosa|idli|vada|upma|uttapam|sambar|rasam|pongal|filter coffee/i, '/images/south-indian.jpg'],
  [/biryani|pulao|rice/i, '/images/biryani.jpg'],
  [/chaat|puri|bhel|pav|samosa|tikki|kebab|roll/i, '/images/street-food.jpg'],
  [/paneer|naan|roti|dal|curry|masala|kofta|palak|shahi|butter chicken/i, '/images/north-indian.jpg'],
  [/noodle|chow|manchurian|fried rice|chilli|chili|schezwan|chinese/i, '/images/chinese.jpg'],
  [/salad|soup|smoothie|bowl|grill|quinoa|sprout/i, '/images/healthy.jpg'],
  [/fish|prawn|shrimp|crab|seafood/i, '/images/seafood.jpg'],
  [/gulab|jamun|jalebi|kulfi|halwa|dessert|cake|kheer|rasmalai|laddu/i, '/images/desserts.jpg'],
]

export function cuisineImage(cuisine?: string | null): string {
  if (cuisine && CUISINE_IMAGES[cuisine]) return CUISINE_IMAGES[cuisine]
  return '/images/thali.jpg'
}

export function dishImage(name: string, kind?: string, cuisine?: string | null): string {
  for (const [pattern, image] of DISH_KEYWORDS) {
    if (pattern.test(name)) return image
  }
  if (kind === 'nonveg') return '/images/biryani.jpg'
  if (cuisine && CUISINE_IMAGES[cuisine]) return CUISINE_IMAGES[cuisine]
  return '/images/thali.jpg'
}

export interface ImageCredit {
  file: string
  title: string
  source: string
  author: string
  license: string
  licenseUrl: string
}

export const IMAGE_CREDITS: ImageCredit[] = [
  {
    file: 'hero.jpg',
    title: 'Indian - Food',
    source: 'https://commons.wikimedia.org/wiki/File:Indian_-_Food.jpg',
    author: 'Vivek3dartist',
    license: 'CC BY-SA 4.0',
    licenseUrl: 'https://creativecommons.org/licenses/by-sa/4.0',
  },
  {
    file: 'banner.jpg',
    title: 'Indian vegetarian thali',
    source: 'https://commons.wikimedia.org/wiki/File:Indian_vegetarian_thali,.jpg',
    author: 'Shuchi999',
    license: 'CC BY-SA 4.0',
    licenseUrl: 'https://creativecommons.org/licenses/by-sa/4.0',
  },
  {
    file: 'biryani.jpg',
    title: 'Chicken Hyderabadi Biryani',
    source: 'https://commons.wikimedia.org/wiki/File:Chicken_Hyderabadi_Biryani.JPG',
    author: 'Dheerajk88',
    license: 'CC BY-SA 4.0',
    licenseUrl: 'https://creativecommons.org/licenses/by-sa/4.0',
  },
  {
    file: 'south-indian.jpg',
    title: 'Mysore Masala Dosa',
    source: 'https://commons.wikimedia.org/wiki/File:Mysore_Masala_Dosa.jpg',
    author: 'Arjunm101',
    license: 'CC BY-SA 3.0',
    licenseUrl: 'https://creativecommons.org/licenses/by-sa/3.0/',
  },
  {
    file: 'street-food.jpg',
    title: 'Papri chaat with daal and empanadas',
    source: 'https://commons.wikimedia.org/wiki/File:Papri_chaat_with_daal_and_empanadas.jpg',
    author: 'Dave Miller',
    license: 'CC BY 2.0',
    licenseUrl: 'https://creativecommons.org/licenses/by/2.0',
  },
  {
    file: 'north-indian.jpg',
    title: 'Paneer Makhani India August 2013',
    source: 'https://commons.wikimedia.org/wiki/File:Paneer_Makhani_India_August_2013.jpg',
    author: 'Divya Kudua',
    license: 'CC BY 2.0',
    licenseUrl: 'https://creativecommons.org/licenses/by/2.0',
  },
  {
    file: 'chinese.jpg',
    title: 'Chow Mein in Meerut, India',
    source: 'https://commons.wikimedia.org/wiki/File:Chow_Mein_in_Meerut,_India.jpg',
    author: 'Ravi Dwivedi',
    license: 'CC BY-SA 4.0',
    licenseUrl: 'https://creativecommons.org/licenses/by-sa/4.0',
  },
  {
    file: 'healthy.jpg',
    title: 'Indian salad',
    source: 'https://commons.wikimedia.org/wiki/File:Indian_salad.jpg',
    author: 'Titodutta',
    license: 'CC BY-SA 4.0',
    licenseUrl: 'https://creativecommons.org/licenses/by-sa/4.0',
  },
  {
    file: 'seafood.jpg',
    title: 'Fish Curry',
    source: 'https://commons.wikimedia.org/wiki/File:Fish_Curry.jpg',
    author: 'Gaurav Dhwaj Khadka',
    license: 'CC BY-SA 4.0',
    licenseUrl: 'https://creativecommons.org/licenses/by-sa/4.0',
  },
  {
    file: 'desserts.jpg',
    title: 'Gulab jamun',
    source: 'https://commons.wikimedia.org/wiki/File:Gulab_jamun.jpg',
    author: 'Sharath Prasad',
    license: 'CC BY-SA 4.0',
    licenseUrl: 'https://creativecommons.org/licenses/by-sa/4.0',
  },
  {
    file: 'thali.jpg',
    title: 'A thali with daal roti bhindi ki sabzi and mango pickle',
    source:
      'https://commons.wikimedia.org/wiki/File:A_thali_with_daal_roti_bhindi_ki_sabzi_and_mango_pickle.jpg',
    author: 'Devika',
    license: 'CC BY-SA 2.0',
    licenseUrl: 'https://creativecommons.org/licenses/by-sa/2.0',
  },
]
