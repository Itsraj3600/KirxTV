package com.kirxtv.app.ui.billing

import android.content.Intent
import android.graphics.Bitmap
import android.net.Uri
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.unit.dp
import com.google.zxing.BarcodeFormat
import com.google.zxing.qrcode.QRCodeWriter
import com.kirxtv.core.design.theme.KirxColors
import com.kirxtv.core.design.theme.KirxSpacing
import com.kirxtv.core.network.api.KirxApi
import com.kirxtv.core.network.auth.TokenStore
import com.kirxtv.core.network.model.*
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

@Composable
fun PlansCheckoutScreen(
    api: KirxApi,
    tokenStore: TokenStore
) {
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    val clipboard = LocalClipboardManager.current

    var countryCode by remember { mutableStateOf("DEFAULT") }
    var plans by remember { mutableStateOf<List<PlanDto>>(emptyList()) }
    var promoInput by remember { mutableStateOf("") }
    var voucherInput by remember { mutableStateOf("") }
    var utrInput by remember { mutableStateOf("") }
    var activeOrder by remember { mutableStateOf<OrderResponse?>(null) }
    var orderStatus by remember { mutableStateOf("pending") }
    var message by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(Unit) {
        runCatching {
            val resp = api.getPlans()
            countryCode = resp.countryCode
            plans = resp.plans
        }
    }

    // Live payment-status polling when an order is pending
    LaunchedEffect(activeOrder?.orderCode) {
        val code = activeOrder?.orderCode ?: return@LaunchedEffect
        while (orderStatus == "pending") {
            delay(5_000L)
            runCatching {
                val st = api.getOrderStatus(code)
                orderStatus = st.status
                if (st.status == "verified") {
                    message = "Payment verified! Your subscription is now active."
                }
            }
        }
    }

    LazyColumn(
        modifier = Modifier
            .fillMaxSize()
            .background(KirxColors.Canvas)
            .padding(KirxSpacing.Medium),
        verticalArrangement = Arrangement.spacedBy(KirxSpacing.Medium)
    ) {
        item {
            Text("Plans & Billing ($countryCode)", style = MaterialTheme.typography.headlineLarge)
            message?.let {
                Spacer(Modifier.height(KirxSpacing.Unit))
                Text(it, color = KirxColors.Success, style = MaterialTheme.typography.bodyMedium)
            }
        }

        // Free Trial CTA
        item {
            OutlinedButton(
                onClick = {
                    scope.launch {
                        runCatching {
                            api.activateTrial(TrialActivateRequest(tokenStore.getOrCreateDeviceId()))
                            message = "7-Day Free Trial activated!"
                        }.onFailure { message = "Trial unavailable: ${it.message}" }
                    }
                },
                modifier = Modifier.fillMaxWidth().height(KirxSpacing.TouchMin)
            ) {
                Text("Start 7-Day Free Trial")
            }
        }

        // Promo code input
        item {
            OutlinedTextField(
                value = promoInput,
                onValueChange = { promoInput = it },
                label = { Text("Promo Code (Optional)") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth()
            )
        }

        // Country-aware plan cards
        items(plans, key = { it.code }) { plan ->
            val priceDisplay = String.format("%.2f %s", plan.amountMinor / 100.0, plan.currency)
            Surface(
                color = KirxColors.SurfaceCard,
                shape = RoundedCornerShape(KirxSpacing.Unit),
                modifier = Modifier
                    .fillMaxWidth()
                    .border(1.dp, KirxColors.HairlineBorder, RoundedCornerShape(KirxSpacing.Unit))
            ) {
                Column(Modifier.padding(KirxSpacing.Medium)) {
                    Text(plan.name, style = MaterialTheme.typography.headlineMedium)
                    Text(priceDisplay, style = MaterialTheme.typography.displayLarge, color = KirxColors.Accent)
                    Text(
                        "${plan.maxScreens} screen(s) • Up to ${plan.maxResolution}p • ${if (plan.allowExternalDisplay) "TV/Cast Enabled" else "Phone Only"}",
                        style = MaterialTheme.typography.bodyMedium
                    )
                    Spacer(Modifier.height(KirxSpacing.Unit))
                    Button(
                        onClick = {
                            scope.launch {
                                val method = if (countryCode == "IN") "upi" else "interac"
                                runCatching {
                                    activeOrder = api.createOrder(
                                        CreateOrderRequest(
                                            planCode = plan.code,
                                            method = method,
                                            promoCode = promoInput.trim().ifBlank { null }
                                        )
                                    )
                                    orderStatus = "pending"
                                }.onFailure { message = "Order failed: ${it.message}" }
                            }
                        },
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Text(if (countryCode == "IN") "Pay via UPI" else "Pay via Interac e-Transfer")
                    }
                }
            }
        }

        // Active Order Payment Instructions (Interac CA or Direct UPI IN)
        activeOrder?.let { ord ->
            item {
                Surface(
                    color = KirxColors.SurfaceSheet,
                    shape = RoundedCornerShape(KirxSpacing.Unit),
                    modifier = Modifier
                        .fillMaxWidth()
                        .border(1.dp, KirxColors.Accent, RoundedCornerShape(KirxSpacing.Unit))
                ) {
                    Column(Modifier.padding(KirxSpacing.Medium), verticalArrangement = Arrangement.spacedBy(KirxSpacing.Unit)) {
                        Text("Order ${ord.orderCode} (${orderStatus.uppercase()})", style = MaterialTheme.typography.headlineMedium)
                        Text("Exact Amount: ${ord.amountDisplay} ${ord.currency}", color = KirxColors.Warning)

                        ord.interac?.let { interac ->
                            Text("Send Interac e-Transfer (Autodeposit) to:")
                            OutlinedButton(onClick = { clipboard.setText(AnnotatedString(interac.email)) }) {
                                Text("Copy Email: ${interac.email}")
                            }
                            OutlinedButton(onClick = { clipboard.setText(AnnotatedString(interac.memo)) }) {
                                Text("Copy Memo: ${interac.memo}")
                            }
                        }

                        ord.upi?.let { upi ->
                            val qrBitmap = remember(upi.upiUri) { generateQrBitmap(upi.upiUri, 512) }
                            qrBitmap?.let { bmp ->
                                Image(
                                    bitmap = bmp.asImageBitmap(),
                                    contentDescription = "Dynamic UPI QR Code",
                                    modifier = Modifier
                                        .size(220.dp)
                                        .align(Alignment.CenterHorizontally)
                                        .background(androidx.compose.ui.graphics.Color.White, RoundedCornerShape(8.dp))
                                        .padding(8.dp)
                                )
                            }
                            Button(
                                onClick = {
                                    runCatching {
                                        context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(upi.upiUri)))
                                    }.onFailure {
                                        message = "No UPI app found. Scan the QR code or copy UPI ID."
                                    }
                                },
                                modifier = Modifier.fillMaxWidth()
                            ) {
                                Text("Open UPI App (${upi.exactAmount} INR)")
                            }
                            OutlinedButton(onClick = { clipboard.setText(AnnotatedString(upi.vpa)) }) {
                                Text("Copy UPI ID: ${upi.vpa}")
                            }
                            OutlinedTextField(
                                value = utrInput,
                                onValueChange = { utrInput = it },
                                label = { Text("12-digit UTR / Reference (Optional)") },
                                singleLine = true,
                                modifier = Modifier.fillMaxWidth()
                            )
                            Button(
                                onClick = {
                                    scope.launch {
                                        runCatching {
                                            api.submitOrderRef(ord.orderCode, SubmitRefRequest(utrInput.trim()))
                                            message = "UTR submitted for instant verification!"
                                        }
                                    }
                                },
                                enabled = utrInput.trim().length >= 6
                            ) {
                                Text("Submit UTR")
                            }
                        }
                    }
                }
            }
        }

        // Redeem Voucher Key
        item {
            Surface(
                color = KirxColors.SurfaceCard,
                shape = RoundedCornerShape(KirxSpacing.Unit),
                modifier = Modifier
                    .fillMaxWidth()
                    .border(1.dp, KirxColors.HairlineBorder, RoundedCornerShape(KirxSpacing.Unit))
            ) {
                Column(Modifier.padding(KirxSpacing.Medium), verticalArrangement = Arrangement.spacedBy(KirxSpacing.Unit)) {
                    Text("Redeem Voucher Key", style = MaterialTheme.typography.headlineMedium)
                    OutlinedTextField(
                        value = voucherInput,
                        onValueChange = { voucherInput = it },
                        label = { Text("KX-XXXX-XXXX-XXXX") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth()
                    )
                    Button(
                        onClick = {
                            scope.launch {
                                runCatching {
                                    api.redeemVoucher(RedeemVoucherRequest(voucherInput.trim()))
                                    message = "Voucher redeemed! Subscription activated."
                                    voucherInput = ""
                                }.onFailure { message = "Invalid voucher: ${it.message}" }
                            }
                        },
                        enabled = voucherInput.isNotBlank()
                    ) {
                        Text("Redeem Key")
                    }
                }
            }
        }
    }
}

private fun generateQrBitmap(content: String, sizePx: Int): Bitmap? = runCatching {
    val matrix = QRCodeWriter().encode(content, BarcodeFormat.QR_CODE, sizePx, sizePx)
    val bmp = Bitmap.createBitmap(sizePx, sizePx, Bitmap.Config.RGB_565)
    for (x in 0 until sizePx) {
        for (y in 0 until sizePx) {
            bmp.setPixel(x, y, if (matrix.get(x, y)) android.graphics.Color.BLACK else android.graphics.Color.WHITE)
        }
    }
    bmp
}.getOrNull()
