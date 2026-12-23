// A System.ServiceModel shim for the AZtec plugin on CoreCLR.
//
// The plugin (.NET Framework 4.5.2) finds WCF through an assembly named
// System.ServiceModel, version 4.0.0.0. This assembly takes that name. It
// forwards 17 of the plugin's 18 WCF types to the CoreCLR WCF packages, and
// defines the 18th, DuplexClientBase<T>, with the constructor the plugin calls.
// Verified on macOS against AZtec 6.1 on 2026-12-23. See
// oxford/MACOS_TESTING.md, stages 3b and 7.
extern alias WCF;

using System;
using System.Runtime.CompilerServices;

// The 17 System.ServiceModel types the plugin uses as they are.
[assembly: TypeForwardedTo(typeof(WCF::System.ServiceModel.Channels.Binding))]
[assembly: TypeForwardedTo(typeof(WCF::System.ServiceModel.Channels.AddressHeader))]
[assembly: TypeForwardedTo(typeof(WCF::System.ServiceModel.NetTcpBinding))]
[assembly: TypeForwardedTo(typeof(WCF::System.ServiceModel.ServiceContractAttribute))]
[assembly: TypeForwardedTo(typeof(WCF::System.ServiceModel.SessionMode))]
[assembly: TypeForwardedTo(typeof(WCF::System.ServiceModel.ServiceKnownTypeAttribute))]
[assembly: TypeForwardedTo(typeof(WCF::System.ServiceModel.OperationContractAttribute))]
[assembly: TypeForwardedTo(typeof(WCF::System.ServiceModel.FaultContractAttribute))]
[assembly: TypeForwardedTo(typeof(WCF::System.ServiceModel.CommunicationException))]
[assembly: TypeForwardedTo(typeof(WCF::System.ServiceModel.CallbackBehaviorAttribute))]
[assembly: TypeForwardedTo(typeof(WCF::System.ServiceModel.ConcurrencyMode))]
[assembly: TypeForwardedTo(typeof(WCF::System.ServiceModel.FaultException<>))]
[assembly: TypeForwardedTo(typeof(WCF::System.ServiceModel.SecurityMode))]
[assembly: TypeForwardedTo(typeof(WCF::System.ServiceModel.OptionalReliableSession))]
[assembly: TypeForwardedTo(typeof(WCF::System.ServiceModel.ReliableSession))]
[assembly: TypeForwardedTo(typeof(WCF::System.ServiceModel.EndpointAddress))]
[assembly: TypeForwardedTo(typeof(WCF::System.ServiceModel.ClientBase<>))]

namespace System.ServiceModel
{
    // The 18th type: the package's DuplexClientBase plus the .NET Framework
    // constructor (object callback, Binding, EndpointAddress) the plugin calls
    // in its 3 proxies. The CoreCLR package takes an InstanceContext instead.
    public abstract class DuplexClientBase<TChannel>
        : WCF::System.ServiceModel.DuplexClientBase<TChannel>
        where TChannel : class
    {
        protected DuplexClientBase(
            object callbackInstance,
            WCF::System.ServiceModel.Channels.Binding binding,
            WCF::System.ServiceModel.EndpointAddress remoteAddress)
            : base(
                new WCF::System.ServiceModel.InstanceContext(callbackInstance),
                binding,
                remoteAddress)
        {
            CallbackConcurrencySet();
        }

        // The plugin marks its callbacks ConcurrencyMode.Reentrant. Its status
        // callback calls the server (CanInsertTo) before it returns. On
        // CoreCLR that stalled every reply for the plugin's 600 s SendTimeout
        // (2026-12-23). Multiple lets WCF read replies and further callbacks
        // while a callback waits. $AZTEC_CALLBACK_CONCURRENCY=Reentrant keeps
        // the plugin's own setting, to reproduce the stall.
        private void CallbackConcurrencySet()
        {
            string wanted = Environment.GetEnvironmentVariable(
                "AZTEC_CALLBACK_CONCURRENCY") ?? "Multiple";
            WCF::System.ServiceModel.ConcurrencyMode mode;
            if (!Enum.TryParse(wanted, true, out mode))
            {
                mode = WCF::System.ServiceModel.ConcurrencyMode.Multiple;
            }
            WCF::System.ServiceModel.CallbackBehaviorAttribute callback = null;
            foreach (var behavior in Endpoint.EndpointBehaviors)
            {
                var found = behavior as WCF::System.ServiceModel.CallbackBehaviorAttribute;
                if (found != null)
                {
                    callback = found;
                }
            }
            if (callback == null)
            {
                callback = new WCF::System.ServiceModel.CallbackBehaviorAttribute();
                Endpoint.EndpointBehaviors.Add(callback);
            }
            callback.ConcurrencyMode = mode;
            callback.UseSynchronizationContext = false;
        }
    }
}
