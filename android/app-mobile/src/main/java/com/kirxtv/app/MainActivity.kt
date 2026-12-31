package com.kirxtv.app

import android.app.PictureInPictureParams
import android.os.Bundle
import android.util.Rational
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.runtime.*
import com.kirxtv.core.design.theme.KirxTheme
import com.kirxtv.core.network.auth.KirxNetworkClient
import com.kirxtv.core.network.auth.TokenStore

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        val tokenStore = TokenStore(applicationContext)
        val api = KirxNetworkClient.create(BuildConfig.API_BASE_URL, tokenStore)

        setContent {
            var pureBlack by remember { mutableStateOf(tokenStore.pureBlackMode) }
            KirxTheme(pureBlackMode = pureBlack) {
                KirxApp(
                    api = api,
                    baseUrl = BuildConfig.API_BASE_URL,
                    tokenStore = tokenStore,
                    pureBlackMode = pureBlack,
                    onTogglePureBlack = { enabled ->
                        pureBlack = enabled
                        tokenStore.pureBlackMode = enabled
                    },
                    onEnterPip = {
                        val params = PictureInPictureParams.Builder()
                            .setAspectRatio(Rational(16, 9))
                            .build()
                        enterPictureInPictureMode(params)
                    }
                )
            }
        }
    }
}
