// Sign-in screen: name plus email or phone, or Google. Twin of LoginView.swift.
// Demo only: the account is kept on this phone and nothing is verified. Real sign-in needs a backend with accounts
// and a Google OAuth client ID (Credential Manager).
package com.kineon.tremortrack.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Email
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.Phone
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.kineon.tremortrack.Account
import com.kineon.tremortrack.Validate

/** What differs between the patient's and the guardian's sign-in. */
data class LoginStyle(val icon: ImageVector, val tint: Color, val title: String, val blurb: String)

@Composable
fun LoginScreen(
    style: LoginStyle, signUp: Boolean, onBack: () -> Unit, onSwitch: () -> Unit,
    find: (String) -> Account?, signIn: (Account) -> Unit,
) {
    BackHandler(onBack = onBack)
    var byEmail by rememberSaveable { mutableStateOf(true) }
    var name by rememberSaveable { mutableStateOf("") }
    var email by rememberSaveable { mutableStateOf("") }
    var phone by rememberSaveable { mutableStateOf("") }
    var google by rememberSaveable { mutableStateOf(false) }

    val contact = if (byEmail) email else phone
    var notFound by rememberSaveable { mutableStateOf(false) }
    val problem = when {
        signUp && name.isBlank() -> "Enter your name."
        byEmail -> Validate.email(email)
        else -> Validate.phone(phone)
    }
    fun submit() {
        if (problem != null) return
        if (signUp) {
            signIn(Account(name.trim(), contact.trim(), if (byEmail) Account.Method.EMAIL else Account.Method.PHONE))
        } else {
            val found = find(contact)
            if (found != null) signIn(found) else notFound = true
        }
    }

    Washed(style.tint) {
        Column(
            Modifier.fillMaxSize().safeDrawingPadding().imePadding().verticalScroll(rememberScrollState())
                .padding(horizontal = 24.dp).padding(top = 40.dp, bottom = 24.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(24.dp),
        ) {
            Row(Modifier.fillMaxWidth()) {
                IconButton(onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back") }
            }
            Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(12.dp)) {
                IconTile(style.icon, style.tint, 84.dp)
                Text(if (signUp) "Sign up as ${style.title}" else "Log in as ${style.title}",
                    style = MaterialTheme.typography.headlineLarge, fontWeight = FontWeight.Bold, textAlign = TextAlign.Center)
                Text(if (signUp) style.blurb else "Welcome back. Enter the email or phone number you signed up with.",
                    color = secondaryText, textAlign = TextAlign.Center)
            }

            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
                    SegmentedButton(byEmail, { byEmail = true }, SegmentedButtonDefaults.itemShape(0, 2)) { Text("Email") }
                    SegmentedButton(!byEmail, { byEmail = false }, SegmentedButtonDefaults.itemShape(1, 2)) { Text("Phone") }
                }
                if (signUp) OutlinedTextField(name, { name = it }, Modifier.fillMaxWidth(), label = { Text("Full name") },
                    leadingIcon = { Icon(Icons.Filled.Person, null) }, singleLine = true,
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Next))
                if (byEmail) {
                    OutlinedTextField(email, { email = it; notFound = false }, Modifier.fillMaxWidth(), label = { Text("Email address") },
                        leadingIcon = { Icon(Icons.Filled.Email, null) }, singleLine = true,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email, imeAction = ImeAction.Go))
                } else {
                    OutlinedTextField(phone, { phone = it; notFound = false }, Modifier.fillMaxWidth(), label = { Text("Phone number") },
                        leadingIcon = { Icon(Icons.Filled.Phone, null) }, singleLine = true,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone, imeAction = ImeAction.Go))
                }
                if (problem != null && contact.isNotEmpty()) {
                    Text(problem, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
                }
                if (notFound) {
                    Text("No ${style.title.lowercase()} account with that ${if (byEmail) "email" else "number"} on this phone. Check it, or sign up.",
                        color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
                }
                Button(::submit, Modifier.fillMaxWidth().height(52.dp), enabled = problem == null) {
                    Text(if (signUp) "Continue" else "Log in", fontWeight = FontWeight.SemiBold)
                }
                TextButton(onSwitch, Modifier.align(Alignment.CenterHorizontally)) {
                    Text(if (signUp) "Already have an account? Log in" else "No account? Sign up")
                }
            }

            if (signUp) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                HorizontalDivider(Modifier.weight(1f))
                Text("or", Modifier.padding(horizontal = 12.dp), color = secondaryText, style = MaterialTheme.typography.bodySmall)
                HorizontalDivider(Modifier.weight(1f))
            }

            OutlinedButton({ google = true }, Modifier.fillMaxWidth().height(52.dp)) {
                Text("G", fontWeight = FontWeight.Bold, color = Kc.Blue)
                Spacer(Modifier.padding(4.dp))
                Text("Continue with Google", fontWeight = FontWeight.SemiBold)
            }

            }

            Text("Demo sign-in: your details stay on this phone. There's no password or code yet.",
                style = MaterialTheme.typography.bodySmall, color = secondaryText, textAlign = TextAlign.Center)
        }
    }

    if (google) ProviderDialog(Account.Method.GOOGLE, onDismiss = { google = false }, done = signIn)
}

/** Stands in for the Google sign-in sheet until real sign-in is set up. */
@Composable
private fun ProviderDialog(method: Account.Method, onDismiss: () -> Unit, done: (Account) -> Unit) {
    var name by rememberSaveable { mutableStateOf("") }
    var email by rememberSaveable { mutableStateOf("") }
    val ok = name.isNotBlank() && Validate.email(email) == null
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("${method.title} (Demo)") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                OutlinedTextField(name, { name = it }, label = { Text("Full name") }, singleLine = true)
                OutlinedTextField(email, { email = it }, label = { Text("Email address") }, singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email))
                Box { Text("Demo: ${method.title} sign-in isn't connected yet, so enter the name and email it would share.",
                    style = MaterialTheme.typography.bodySmall, color = secondaryText) }
            }
        },
        confirmButton = {
            TextButton({ done(Account(name.trim(), email.trim(), method)); onDismiss() }, enabled = ok) { Text("Continue") }
        },
        dismissButton = { TextButton(onDismiss) { Text("Cancel") } },
    )
}
