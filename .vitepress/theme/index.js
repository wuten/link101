import DefaultTheme from 'vitepress/theme'
import BookHome from './BookHome.vue'
import './style.css'

export default {
  extends: DefaultTheme,
  enhanceApp({ app }) { app.component('BookHome', BookHome) }
}
