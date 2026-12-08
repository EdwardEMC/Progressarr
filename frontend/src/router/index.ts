import { createRouter, createWebHistory } from 'vue-router'

import DashboardLayout from '../layouts/DashboardLayout.vue'
import DashboardView from '../views/DashboardView.vue'
import HistoryView from '../views/HistoryView.vue'
import LoginView from '../views/LoginView.vue'
import SettingsView from '../views/settings/SettingsView.vue'
import RadarrSettingsView from '../views/settings/RadarrSettingsView.vue'
import SonarrSettingsView from '../views/settings/SonarrSettingsView.vue'
import SeerrSettings from '../views/settings/SeerrSettingsView.vue'
import SetupView from '../views/SetupView.vue'
import JellyfinSettingsView from '../views/settings/JellyfinSettingsView.vue'

import { useAuthStore } from '../stores/auth'
import { useSetupStore } from '../stores/setup'

const router = createRouter({
  history: createWebHistory(),

  routes: [
    {
      path: '/setup',
      name: 'setup',
      component: SetupView,
    },

    {
      path: '/',
      component: DashboardLayout,
      meta: {
        requiresAuth: true,
      },
      children: [
        {
          path: '',
          name: 'dashboard',
          component: DashboardView,
        },

        {
          path: 'history',
          name: 'history',
          component: HistoryView,
        },
      ],
    },

    {
      path: '/login',
      name: 'login',
      component: LoginView,
    },

    {
      path: '/settings',
      name: 'settings',
      component: SettingsView,
      meta: {
        requiresAuth: true,
      },
    },

    {
      path: '/settings/radarr',
      name: 'settings-radarr',
      component: RadarrSettingsView,
      meta: {
        requiresAuth: true,
      },
    },

    {
      path: '/settings/sonarr',
      name: 'settings-sonarr',
      component: SonarrSettingsView,
      meta: {
        requiresAuth: true,
      },
    },

    {
      path: '/settings/seerr',
      name: 'settings-seerr',
      component: SeerrSettings,
      meta: {
        requiresAuth: true,
      },
    },

    {
      path: '/settings/jellyfin',
      name: 'settings-jellyfin',
      component: JellyfinSettingsView,
      meta: {
        requiresAuth: true,
      },
    },
  ],
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  const setup = useSetupStore()

  if (setup.setupRequired === null) {
    await setup.checkSetup()
  }

  if (setup.setupRequired) {
    // Nobody can be signed in before setup, so don't ask the server yet.
    // Checking here would cache "signed out", and the administrator signed
    // in by completing setup would then be sent to the login page.
    return to.name === 'setup' ? true : { name: 'setup' }
  }

  if (!setup.setupRequired && to.name === 'setup') {
    return {
      name: 'login',
    }
  }

  if (!auth.isAuthenticated && !auth.loading) {
    await auth.checkSession()
  }

  if (to.meta.requiresAuth && !auth.isAuthenticated) {
    return {
      name: 'login',
    }
  }

  if (to.name === 'login' && auth.isAuthenticated) {
    return {
      name: 'dashboard',
    }
  }
})

export default router
