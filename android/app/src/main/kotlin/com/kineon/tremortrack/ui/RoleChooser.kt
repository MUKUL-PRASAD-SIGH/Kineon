// The landing page: two big icons side by side in the centre, Patient and Guardian. Each starts its own sign-in.
package com.kineon.tremortrack.ui

import androidx.compose.foundation.Image
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.Shield
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.Role as SemanticRole
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import com.kineon.tremortrack.R

@Composable
fun RoleChooser(signUp: Boolean, onSwitch: () -> Unit, onPick: (Role) -> Unit) {
    Washed {
        Column(
            Modifier.fillMaxSize().safeDrawingPadding().padding(horizontal = 24.dp),
            horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center,
        ) {
            Image(painterResource(R.drawable.logo), "Kineon logo",
                Modifier.size(132.dp).clip(RoundedCornerShape(30.dp)))
            Spacer(Modifier.height(16.dp))
            Text("Kineon", style = MaterialTheme.typography.displaySmall, fontWeight = FontWeight.Bold)
            Text(if (signUp) "Sign up as" else "Log in as", color = secondaryText, textAlign = TextAlign.Center,
                modifier = Modifier.padding(top = 6.dp, bottom = 36.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(20.dp)) {
                RoleTile("Patient", Icons.Filled.Person, Kc.Teal) { onPick(Role.PATIENT) }
                RoleTile("Guardian", Icons.Filled.Shield, Kc.Indigo) { onPick(Role.GUARDIAN) }
            }
            TextButton(onSwitch, Modifier.padding(top = 28.dp)) {
                Text(if (signUp) "Already have an account? Log in" else "No account? Sign up", fontWeight = FontWeight.SemiBold)
            }
            Disclaimer(Modifier.padding(top = 24.dp))
        }
    }
}

@Composable
private fun RoleTile(title: String, icon: ImageVector, tint: Color, onClick: () -> Unit) {
    Column(
        Modifier.width(140.dp).clip(RoundedCornerShape(24.dp)).clickable(role = SemanticRole.Button, onClick = onClick).padding(8.dp),
        horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        IconTile(icon, tint, 96.dp)
        Text(title, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold)
    }
}
