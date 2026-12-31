package com.kirxtv.app.ui.auth

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import com.kirxtv.core.design.theme.KirxColors
import com.kirxtv.core.design.theme.KirxSpacing
import com.kirxtv.core.network.api.KirxApi
import com.kirxtv.core.network.auth.TokenStore
import com.kirxtv.core.network.model.LoginRequest
import com.kirxtv.core.network.model.RegisterRequest
import com.kirxtv.core.network.model.TasteOnboardingRequest
import kotlinx.coroutines.launch

@Composable
fun AuthScreen(
    api: KirxApi,
    tokenStore: TokenStore,
    onAuthSuccess: (isNewUser: Boolean) -> Unit
) {
    val scope = rememberCoroutineScope()
    var isRegister by remember { mutableStateOf(false) }
    var email by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var displayName by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }
    var loading by remember { mutableStateOf(false) }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(KirxColors.Canvas)
            .padding(KirxSpacing.Large),
        verticalArrangement = Arrangement.Center,
        horizontalAlignment = Alignment.CenterHorizontally
    ) {
        Text("KirxTV", style = MaterialTheme.typography.displayLarge, color = KirxColors.Accent)
        Spacer(Modifier.height(KirxSpacing.Unit))
        Text(
            if (isRegister) "Create your private account" else "Sign in to continue",
            style = MaterialTheme.typography.bodyMedium
        )
        Spacer(Modifier.height(KirxSpacing.XLarge))

        if (isRegister) {
            OutlinedTextField(
                value = displayName,
                onValueChange = { displayName = it },
                label = { Text("Display Name") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth()
            )
            Spacer(Modifier.height(KirxSpacing.Medium))
        }

        OutlinedTextField(
            value = email,
            onValueChange = { email = it },
            label = { Text("Email") },
            singleLine = true,
            modifier = Modifier.fillMaxWidth()
        )
        Spacer(Modifier.height(KirxSpacing.Medium))
        OutlinedTextField(
            value = password,
            onValueChange = { password = it },
            label = { Text("Password") },
            singleLine = true,
            visualTransformation = PasswordVisualTransformation(),
            modifier = Modifier.fillMaxWidth()
        )

        error?.let {
            Spacer(Modifier.height(KirxSpacing.Unit))
            Text(it, color = KirxColors.Accent, style = MaterialTheme.typography.labelMedium)
        }

        Spacer(Modifier.height(KirxSpacing.Large))
        Button(
            onClick = {
                scope.launch {
                    loading = true
                    error = null
                    runCatching {
                        val devId = tokenStore.getOrCreateDeviceId()
                        val resp = if (isRegister) {
                            api.register(RegisterRequest(email.trim(), password, displayName.trim(), devId))
                        } else {
                            api.login(LoginRequest(email.trim(), password, devId))
                        }
                        tokenStore.accessToken = resp.accessToken
                        tokenStore.refreshToken = resp.refreshToken
                        tokenStore.allowExternalDisplay = resp.user?.plan == "pro_family"
                        onAuthSuccess(isRegister)
                    }.onFailure {
                        error = it.message ?: "Authentication failed"
                    }
                    loading = false
                }
            },
            enabled = !loading && email.isNotBlank() && password.length >= 8,
            modifier = Modifier
                .fillMaxWidth()
                .height(KirxSpacing.TouchMin)
        ) {
            Text(if (isRegister) "Create Account" else "Sign In")
        }

        Spacer(Modifier.height(KirxSpacing.Medium))
        TextButton(onClick = { isRegister = !isRegister }) {
            Text(if (isRegister) "Already have an account? Sign In" else "New here? Create Account")
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun TasteOnboardingScreen(
    api: KirxApi,
    onDone: () -> Unit
) {
    val scope = rememberCoroutineScope()
    val allLanguages = listOf("English", "Hindi", "Punjabi", "Tamil", "Telugu", "Korean", "Spanish")
    val allGenres = listOf("Action", "Sci-Fi", "Thriller", "Drama", "Comedy", "Horror", "Documentary")

    val selectedLangs = remember { mutableStateListOf("English") }
    val selectedGenres = remember { mutableStateListOf("Action", "Sci-Fi") }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(KirxColors.Canvas)
            .padding(KirxSpacing.Large)
    ) {
        Text("Personalize KirxTV", style = MaterialTheme.typography.headlineLarge)
        Spacer(Modifier.height(KirxSpacing.Unit))
        Text("Pick your favorite languages & genres for your For You rail.", style = MaterialTheme.typography.bodyMedium)

        Spacer(Modifier.height(KirxSpacing.Large))
        Text("Languages", style = MaterialTheme.typography.headlineMedium)
        Spacer(Modifier.height(KirxSpacing.Unit))
        FlowRow(horizontalArrangement = Arrangement.spacedBy(KirxSpacing.Unit)) {
            allLanguages.forEach { lang ->
                val selected = lang in selectedLangs
                FilterChip(
                    selected = selected,
                    onClick = { if (selected) selectedLangs.remove(lang) else selectedLangs.add(lang) },
                    label = { Text(lang) }
                )
            }
        }

        Spacer(Modifier.height(KirxSpacing.Large))
        Text("Genres", style = MaterialTheme.typography.headlineMedium)
        Spacer(Modifier.height(KirxSpacing.Unit))
        FlowRow(horizontalArrangement = Arrangement.spacedBy(KirxSpacing.Unit)) {
            allGenres.forEach { genre ->
                val selected = genre in selectedGenres
                FilterChip(
                    selected = selected,
                    onClick = { if (selected) selectedGenres.remove(genre) else selectedGenres.add(genre) },
                    label = { Text(genre) }
                )
            }
        }

        Spacer(Modifier.weight(1f))
        Button(
            onClick = {
                scope.launch {
                    runCatching {
                        api.saveTaste(
                            TasteOnboardingRequest(
                                preferredLanguages = selectedLangs.toList(),
                                preferredGenres = selectedGenres.toList()
                            )
                        )
                    }
                    onDone()
                }
            },
            modifier = Modifier
                .fillMaxWidth()
                .height(KirxSpacing.TouchMin)
                .border(1.dp, KirxColors.HairlineBorder, RoundedCornerShape(KirxSpacing.Unit))
        ) {
            Text("Start Watching")
        }
    }
}
